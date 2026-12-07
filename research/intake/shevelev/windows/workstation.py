"""Локальная сборка/проверка рабочего места и закрытых возвратных файлов."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import webbrowser
import zipfile

BASE = Path(__file__).resolve().parent
EDITOR = BASE / "research/intake/shevelev/editor"
sys.path.insert(0, str(EDITOR if EDITOR.is_dir() else BASE.parent / "editor"))
import server
from intake import load_batch, require, sha

DATA_ZIP = "DialogLab_QC_Private.zip"
AUDIO_ZIP = "DialogLab_Shevelev_Audio.zip"


def install_member(z, name, target, digest):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and sha(target) == digest:
        return
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as dst:
        tmp = Path(dst.name)
    try:
        with z.open(name) as src, tmp.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        require(sha(tmp) == digest, "Не совпадает SHA-256: " + name)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def prepare(base=BASE):
    config = json.loads((base / "transfer.json").read_bytes())
    private = base / DATA_ZIP
    missing = {
        n: h
        for n, h in config["files"].items()
        if not (base / n).is_file() or sha(base / n) != h
    }
    if missing:
        require(
            private.is_file(),
            f"Положите {DATA_ZIP} рядом с launcher.bat, не распаковывая.",
        )
        require(
            sha(private) == config["private_sha256"], "Неверная версия закрытого ZIP"
        )
        with zipfile.ZipFile(private) as z:
            require(
                sorted(z.namelist()) == sorted(config["files"]),
                "Неверный состав закрытого ZIP",
            )
            for n, h in missing.items():
                install_member(z, n, base / n, h)
    batch = base / "data/raw/shevelev" / config["batch"]
    receipt, rows, edits = load_batch(batch)
    require(
        sha(batch / "receipt.json") == config["receipt_sha256"]
        and sha(batch / "metadata/manifest.json") == config["manifest_sha256"]
        and set(receipt["checked_ids"]) == set(rows),
        "Неверная партия",
    )
    missing = [
        r
        for r in rows.values()
        if not (batch / r["path"]).is_file() or sha(batch / r["path"]) != r["sha256"]
    ]
    if missing:
        archive = base / AUDIO_ZIP
        if not archive.is_file():
            delivery = json.loads((base / "split_receipt.json").read_bytes())
            for p in delivery["parts"]:
                part = base / f"DialogLab_Shevelev_Audio_{p['part']:02}_of_10.zip"
                require(
                    part.is_file(),
                    f"Положите {AUDIO_ZIP} или все 10 исходных ZIP-частей рядом с launcher.bat. Отсутствует {part.name}.",
                )
                require(sha(part) == p["wrapper_sha256"], "Неверная часть " + part.name)
            assembler = base / "assemble_dialoglab_shevelev.py"
            require(sha(assembler) == delivery["assembler_sha256"], "Неверный сборщик")
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(assembler),
                    "--directory",
                    str(base),
                    "--output",
                    str(archive),
                ],
                check=True,
            )
        require(
            sha(archive) == receipt["audio_archive_sha256"],
            "Не совпадает SHA-256 полного аудиоархива",
        )
        with zipfile.ZipFile(archive) as z:
            for r in missing:
                install_member(z, r["path"], batch / r["path"], r["sha256"])
    sources = {}
    media = {}
    for cid in sorted(rows):
        r = rows[cid]
        sources[cid] = server.load_source(
            batch, config["receipt_sha256"], r, edits[cid]
        )
        media[cid] = batch / r["path"]
    return sources, media


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def backup(dbpath):
    require(dbpath.is_file(), "Сначала запустите редактор")
    dest = dbpath.parent / "backups" / ("QC-" + stamp() + ".sqlite3")
    dest.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(dbpath)) as src, closing(sqlite3.connect(dest)) as dst:
        src.backup(dst)
        require(
            dst.execute("PRAGMA integrity_check").fetchone() == ("ok",),
            "Повреждена резервная копия",
        )
    return dest


def verify_return(path, sources):
    def check(value):
        require(isinstance(value, dict), "Некорректный JSON записи")
        cid = value.get("call_id")
        require(cid in sources, "Неизвестный звонок")
        server.validate_export(value, sources[cid][0])
        require(
            value["base_revision"] or value["parts"] == sources[cid][1],
            "Исправления без сохранённой ревизии",
        )
        return cid

    if path.suffix.lower() == ".json":
        return [check(json.loads(path.read_bytes()))]
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(
            "index.json" in names
            and len(names) == len(set(names))
            and all(e.file_size < 8_000_000 for e in z.infolist()),
            "Неверная структура возврата",
        )
        idx = json.loads(z.read("index.json"))
        require(
            idx["format"] == "DialogLab-return-2"
            and set(names) == {"index.json", *idx["files"]}
            and idx["files"],
            "Неверный индекс",
        )
        ids = []
        for n, h in idx["files"].items():
            data = z.read(n)
            require(hashlib.sha256(data).hexdigest() == h, "Неверный хеш JSON")
            cid = check(json.loads(data))
            require(n == cid + ".json", "Имя файла расходится с ID")
            ids.append(cid)
        return ids


def export_return(work, sources, store):
    dest = work / "return" / ("DialogLab-return-" + stamp() + ".zip")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Единый снимок даже при открытом редакторе.
    with tempfile.TemporaryDirectory(dir=work) as td:
        snap = Path(td) / "snapshot.sqlite3"

        with (
            closing(sqlite3.connect(store.path)) as src,
            closing(sqlite3.connect(snap)) as dst,
        ):
            src.backup(dst)
        reader = server.Store(snap)
        temp = Path(td) / "return.zip"
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as z:
            index = {}
            for cid, (source, initial) in sources.items():
                draft = reader.read(source, initial)
                if draft["revision"] == 0:
                    continue
                obj = server.make_export(source, draft)
                server.validate_export(obj, source)
                data = json.dumps(obj, ensure_ascii=False, indent=2).encode()
                n = cid + ".json"
                index[n] = hashlib.sha256(data).hexdigest()
                z.writestr(n, data)
            require(index, "Пока нет сохранённых правок или подтверждений")
            z.writestr(
                "index.json",
                json.dumps({"format": "DialogLab-return-2", "files": index}),
            )
        verify_return(temp, sources)
        temp.replace(dest)
    return dest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=["start", "check", "backup", "restore", "return", "verify"],
        nargs="?",
        default="start",
    )
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument(
        "--batch",
        type=Path,
        help="Проверить возврат по принятой партии в исследовательском репозитории",
    )
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    work = BASE / "work"
    db = work / "revisions.sqlite3"
    if args.action == "backup":
        print(backup(db))
        return
    if args.action == "restore":
        require(
            args.file is not None and args.file.is_file(),
            "Укажите резервную копию SQLite",
        )
        require(
            not db.exists(),
            "Восстановление возможно в свежую папку комплекта до первого запуска. Существующая история сохранена.",
        )
        work.mkdir(exist_ok=True)

        with tempfile.TemporaryDirectory(dir=work) as td:
            snap = Path(td) / "restore.sqlite3"
            shutil.copyfile(args.file, snap)
            with closing(sqlite3.connect(snap)) as con:
                require(
                    con.execute("PRAGMA integrity_check").fetchone() == ("ok",),
                    "Повреждена база",
                )
                con.execute("SELECT source,rev,saved,parts FROM revisions LIMIT 1")
            # Exclusive create avoids replacing a live database.
            if os.name == "nt":
                snap.rename(db)
            else:
                os.link(snap, db)
        print(db)
        return
    if args.batch:
        require(
            args.action == "verify" and args.file is not None,
            "--batch применяется при проверке возврата",
        )
        receipt, rows, edits = load_batch(args.batch)
        rh = sha(args.batch / "receipt.json")
        sources = {
            cid: server.load_source(args.batch, rh, rows[cid], edits[cid])
            for cid in receipt["checked_ids"]
        }
        print("Проверено записей:", len(verify_return(args.file, sources)))
        return
    sources, media = prepare()
    if args.action == "check":
        print("Контрольные суммы проверены. Записей:", len(sources))
        return
    if args.action == "verify":
        require(args.file is not None, "Укажите полученный ZIP или JSON")
        print("Проверено записей:", len(verify_return(args.file, sources)))
        return
    store = server.Store(db)
    (work / "evidence").mkdir(exist_ok=True)
    if args.action == "return":
        print(export_return(work, sources, store))
        return
    with ThreadingHTTPServer(
        ("127.0.0.1", args.port), server.handler_for(sources, media, store)
    ) as http:
        url = f"http://127.0.0.1:{http.server_port}/"
        print("Откройте в браузере:", url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        sqlite3.Error,
        zipfile.BadZipFile,
        subprocess.CalledProcessError,
    ) as e:
        print("Ошибка:", e, file=sys.stderr)
        sys.exit(1)
