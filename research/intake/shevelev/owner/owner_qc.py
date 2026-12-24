"""Разовая загрузка технических черновиков в отдельную установку Windows QC."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path, PurePosixPath

BASE = Path(__file__).resolve().parent.parent
EDITOR = BASE / "research/intake/shevelev/editor"
sys.path.insert(0, str(EDITOR if EDITOR.is_dir() else BASE / "editor"))
import server
from intake import load_batch, sha

# S2-QC Windows x64, dl-full-1 и каноническая карта code -> id всех calls.
TRANSFER = "93487d24b89b49106dc7bcc9d837b57c2b4898a9eccc4fe79bdd2b1b6852977a"
LOCK = "425910d32454e8c31eca203fac7b2e768a14010edbce3ec07d644099e44edc44"
CODE_MAP = "a210a180715d6c03337997701d2562b008af46b77df11c9c8a725d1ae66f0e1b"


class InstallError(ValueError):
    """Безопасное пояснение без содержания записей или имён файлов."""


def require(valid, message):
    if not valid:
        raise InstallError(message)


def digest(value):
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return hashlib.sha256(raw).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Повтор поля JSON")
    return obj


def sources(base):
    """Только чтение. Восстановление исходников выполняется штатным launcher.bat."""
    raw = (base / "transfer.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == TRANSFER, "Другая поставка S2-QC")
    config = json.loads(raw)
    for name, checksum in config["files"].items():
        require(sha(base / name) == checksum, "Изменена партия или анализ")
    batch = base / "data/raw/shevelev" / config["batch"]
    receipt, rows, edits = load_batch(batch)
    require(set(rows) == set(receipt["checked_ids"]), "Неполная партия SH")
    # В поставке Windows load_source берёт анализ из корня своего экземпляра.
    require(server.ROOT == base, "Выбран редактор из другой папки")
    result = {}
    for cid, row in rows.items():
        require(sha(batch / row["path"]) == row["sha256"], "Другая версия FLAC")
        if row["path"].startswith("calls/"):
            result[cid] = server.load_source(
                batch, config["receipt_sha256"], row, edits[cid]
            )[0]
    require(len(result) == 47, "Ожидаются 47 основных SH")
    return result


def read_records(folder):
    manifest = json.loads(
        (folder / "manifest.json").read_bytes(), object_pairs_hook=unique
    )
    files = manifest["files"]
    require(
        manifest["format"] == "owner-1"
        and manifest["lock"] == LOCK
        and isinstance(files, dict)
        and manifest["release"] == digest(files),
        "Другая версия Owner или повреждён индекс",
    )
    records = {}
    for name, checksum in files.items():
        rel = PurePosixPath(name)
        require(
            rel.parts
            and not rel.is_absolute()
            and rel.as_posix() == name
            and ".." not in rel.parts
            and "\\" not in name
            and ":" not in name,
            "Путь вне Owner",
        )
        path = folder / rel
        require(path.resolve().is_relative_to(folder.resolve()), "Ссылка вне Owner")
        if rel.parts[0] == "records":
            require(re.fullmatch(r"records/T[0-9]{2}\.json", name), "Неверный код SH")
            raw = path.read_bytes()
            require(hashlib.sha256(raw).hexdigest() == checksum, "Повреждён черновик")
            record = json.loads(raw, object_pairs_hook=unique)
            require(record["code"] == rel.stem, "Код и имя файла различаются")
            records[rel.stem] = record
        else:
            require(sha(path) == checksum, "Повреждён файл Owner")
    require(
        digest({code: rec["id"] for code, rec in records.items()}) == CODE_MAP,
        "Коды записей не соответствуют dl-full-1",
    )
    return records


def drafts(records, originals):
    require(
        len(records) == len(originals)
        and {r["id"] for r in records.values()} == set(originals),
        "Несовпадение ID основных SH",
    )
    result = {}
    for record in records.values():
        require(
            record.get("parent", LOCK) == LOCK
            and record.get("version", "owner-derived-1") == "owner-derived-1"
            and record.get("status", "pending") == "pending"
            and record.get("confirmations", []) == []
            and record.get("released", False) is False,
            "Ожидается черновик Owner без подтверждений и допуска",
        )
        src = originals[record["id"]]
        key = src["analysis_sha256"]
        bounds = [[p["start"], p["end"]] for p in src["parts"]]
        require(
            key not in result
            and record["sha"] == [src["sha256"]]
            and record["oldsha"] == key
            and not src["context"]
            and record.get("group", src["group"]) == src["group"]
            and record.get("bounds", bounds) == bounds
            and record.get("kind", "calls") == "calls",
            "Другая запись или версия анализа",
        )
        parts = record["qc"]
        server.validate(parts, src)
        require(
            all(
                role == "unknown"
                for p in parts
                for roles in p["cluster_roles"].values()
                for role in roles.values()
            ),
            "Голос из черновика не определяет роль кластера",
        )
        projected = [[] for _ in parts]
        for n, turn in enumerate(record["turns"]):
            part = turn["part"]
            require(type(part) is int and 1 <= part <= len(parts), "Номер части")
            require(
                turn.get("n", n) == n and isinstance(turn["flags"], list),
                "Порядок реплик или флаги",
            )
            item = {k: turn[k] for k in ("start", "end", "role", "text")}
            item["flags"] = sorted(set(turn["flags"]) & server.qc.FLAGS)
            projected[part - 1].append(item)
        actual = [
            [dict(t, flags=sorted(t.get("flags", []))) for t in p["turns"]]
            for p in parts
        ]
        require(
            record["turns"] and digest(actual) == digest(projected),
            "Реплики Owner и Windows QC различаются",
        )
        result[key] = (src, parts)
    return result


def empty(db):
    require(
        db.execute("SELECT 1 FROM revisions LIMIT 1").fetchone() is None
        and db.execute("SELECT 1 FROM qc_events LIMIT 1").fetchone() is None,
        "В work уже есть версии или подтверждения. Продолжайте через launcher.bat.",
    )


def install(work, items, check_only=False):
    """Начинаем с пустого корня или пустой служебной базы после launcher.bat."""
    require(not work.is_symlink() and not work.is_junction(), "Ссылка вместо work")
    target = work / "revisions.sqlite3"
    if work.exists():
        for path in work.iterdir():
            require(not path.is_symlink() and not path.is_junction(), "Ссылка в work")
            require(
                (path == target and path.is_file() and path.stat().st_nlink == 1)
                or (
                    path.name == "evidence"
                    and path.is_dir()
                    and not any(path.iterdir())
                ),
                "Нужна отдельная чистая папка work",
            )
    existing = target.exists()
    if existing:
        with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as db:
            empty(db)
    if check_only:
        return
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work.parent, prefix="OwnerQC-") as td:
        staged = Path(td) / "seed.sqlite3"
        store = server.Store(staged)
        for key, (src, parts) in items.items():
            store.save(src, {"analysis_sha256": key, "revision": 0, "parts": parts})
            obj = server.make_export(src, store.read(src, []))
            server.validate_export(obj, src)
            require(
                obj["base_revision"] == 1
                and obj["parts"] == parts
                and not obj["events"]
                and obj["qc_state"] == "pending"
                and obj["expert_clearance"] is None,
                "Ошибка подготовки черновика",
            )
        # launcher.bat мог создать пустую базу. Повторно проверяем под блокировкой.
        if existing:
            with (
                closing(sqlite3.connect(target.as_uri() + "?mode=rw", uri=True)) as db,
                db,
            ):
                db.execute("ATTACH DATABASE ? AS seed", (str(staged),))
                db.execute("BEGIN IMMEDIATE")
                empty(db)
                cols = "source,rev,saved,parts"
                db.execute(
                    f"INSERT INTO main.revisions({cols}) SELECT {cols} FROM seed.revisions"
                )
        elif os.name == "nt":
            staged.rename(target)
        else:
            os.link(staged, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    items = drafts(read_records(BASE / "Owner"), sources(BASE))
    install(BASE / "work", items, args.check)
    print("Проверено записей", len(items))
    if not args.check:
        print(
            "Черновики сохранены. Подтверждений QC нет. Далее используйте launcher.bat."
        )


if __name__ == "__main__":
    try:
        main()
    except InstallError as err:
        print("Загрузка остановлена.", err, file=sys.stderr)
        sys.exit(1)
    except (
        OSError,
        sqlite3.Error,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as err:
        # Не раскрываем частные данные из ошибок чтения, JSON или базы.
        print("Загрузка остановлена.", type(err).__name__, file=sys.stderr)
        print(
            "Проверьте комплект и отдельный корень S2-QC. Если работа уже начата,"
            " продолжайте через launcher.bat.",
            file=sys.stderr,
        )
        sys.exit(1)
