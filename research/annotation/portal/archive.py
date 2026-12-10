"""Экспорт окончательных бланков и согласованные снимки для закрытого хранения."""

from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import zipfile

from . import science, store
from .store import audit, check, encoded


def research_export(db, actor):
    """Пока сбор открыт, показываем содержимое только завершённых панелей."""
    buffer = io.BytesIO()
    agreement_cases = []
    groups = {}
    research = []
    fixtures = []
    calls = []
    closed = bool(db.execute("SELECT closed FROM instance").fetchone()[0])
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        hashes = {}

        def add(name, data):
            if isinstance(data, str):
                data = data.encode()
            hashes[name] = hashlib.sha256(data).hexdigest()
            z.writestr(name, data)

        for result in db.execute("SELECT id FROM calls ORDER BY id").fetchall():
            alias = result["id"]
            c = store.get_call(db, alias)
            groups[alias] = c["group_alias"]
            assignments = store.assignments(db, alias)
            ready = store.may_reveal(assignments)
            desc = {
                k: c[k]
                for k in (
                    "alias",
                    "group_alias",
                    "call_id",
                    "case_group",
                    "contact",
                    "source",
                    "source_sha256",
                    "manifest_sha256",
                    "analysis_sha256",
                    "qc_revision",
                    "media_sha256",
                    "release_sha256",
                )
            }
            desc.update(
                ready=ready,
                assignments=[
                    {"expert": r["expert"], "status": r["status"]} for r in assignments
                ],
            )
            calls.append(desc)
            if not (closed or ready):
                continue
            if ready:
                store.lock_case(db, alias, actor)
            forms = []
            prefix = f"calls/{alias}/"
            for row in store.primary_data(db, alias):
                name = row["expert"] + ".json"
                add(prefix + "primary/" + name, row["form"])
                add(prefix + "assignments/" + name, row["package"])
                forms.append(json.loads(row["form"]))
            if not ready:
                continue
            add(prefix + "comparison.json", encoded(science.comparison(forms)))
            agreement_cases.append(forms)
            decision = db.execute(
                "SELECT document FROM decisions WHERE call=?", (alias,)
            ).fetchone()
            if decision:
                add(prefix + "decision.json", decision[0])
                c["assignment_sha256"] = forms[0]["assignment_sha256"]
                target = fixtures if c["source"] == "fixture" else research
                target.append(encoded(science.ml_row(c, json.loads(decision[0]))))
        add(
            "agreement.json",
            encoded(science.agreement(agreement_cases, case_groups=groups)),
        )
        add("ml.jsonl", "".join(line + "\n" for line in research))
        add("fixture.jsonl", "".join(line + "\n" for line in fixtures))
        z.writestr(
            "index.json",
            encoded(
                dict(
                    format="DialogLab-expert-export-1",
                    calls=calls,
                    files=hashes,
                    closed=closed,
                )
            ),
        )
    audit(db, actor, "export")
    buffer.seek(0)
    return buffer


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def create_once(path, save):
    path = Path(path).absolute()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "new"
        save(staged)
        os.chmod(staged, 0o600)
        os.link(staged, path)


def backup(s, target):
    def write(path):
        with tempfile.TemporaryDirectory(dir=s.home) as tmp:
            snapshot = Path(tmp) / "snapshot.sqlite3"
            with (
                closing(store.connect(s.db)) as original,
                closing(sqlite3.connect(snapshot)) as copy,
            ):
                original.backup(copy)
                check(
                    copy.execute("PRAGMA integrity_check").fetchone() == ("ok",),
                    "Не удалось проверить снимок",
                )
                paths = {
                    json.loads(r[0])["media_sha256"]
                    for r in copy.execute("SELECT details FROM calls")
                }
            files = {"portal.sqlite3": file_hash(snapshot)}
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
                z.write(snapshot, "portal.sqlite3")
                for digest in sorted(paths):
                    media = s.home / "media" / (digest + ".wav")
                    check(file_hash(media) == digest, "Повреждена экспертная копия")
                    name = "media/" + media.name
                    files[name] = digest
                    z.write(media, name)
                z.writestr(
                    "backup.json", encoded(dict(format="expert-backup-1", files=files))
                )

    create_once(target, write)
    with store.transaction(s) as db:
        audit(db, "operator", "backup")


def restore(s, source):
    s.home.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(
        not any(s.home.iterdir()),
        "Восстановление требует отдельной пустой папки и остановленного приложения",
    )
    with tempfile.TemporaryDirectory(dir=s.home) as tmp:
        stage = Path(tmp)
        media = stage / "media"
        media.mkdir()
        with zipfile.ZipFile(source) as z:
            names = z.namelist()
            check(
                len(names) == len(set(names))
                and {"backup.json", "portal.sqlite3"} <= set(names),
                "Неполная резервная копия",
            )
            manifest = json.loads(z.read("backup.json"))
            hashes = manifest["files"]
            check(
                manifest["format"] == "expert-backup-1"
                and set(hashes) == set(names) - {"backup.json"},
                "Неверный манифест копии",
            )
            for n, h in hashes.items():
                check(
                    n == "portal.sqlite3"
                    or (
                        re.fullmatch(r"media/[0-9a-f]{64}\.wav", n)
                        and n == f"media/{h}.wav"
                    ),
                    "Недопустимый путь",
                )
                dest = stage / n
                with z.open(n) as src, dest.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                check(file_hash(dest) == h, "Файл копии не прошёл проверку")
        dbpath = stage / "portal.sqlite3"
        with closing(store.connect(dbpath)) as db:
            check(
                db.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "Повреждена база",
            )
            check(
                tuple(
                    db.execute(
                        "SELECT site,deployment,fixture FROM instance"
                    ).fetchone()
                )
                == (s.site, s.deployment, s.fixture),
                "Копия другой площадки",
            )

            def medias():
                return {
                    "media/" + json.loads(row[0])["media_sha256"] + ".wav"
                    for row in db.execute("SELECT details FROM calls")
                }

            check(
                medias() == set(hashes) - {"portal.sqlite3"},
                "Состав аудио расходится с базой",
            )
            db.execute("BEGIN IMMEDIATE")
            with db:
                db.execute("DELETE FROM sessions")
                db.execute("DELETE FROM invites")
                db.execute("UPDATE people SET active=0")
                db.execute("UPDATE calls SET enabled=0")
                audit(db, "operator", "restore_access_disabled")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        media.rename(s.home / "media")
        os.link(dbpath, s.db)
