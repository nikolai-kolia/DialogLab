"""Команды координатора на доверенной машине. Веб-процесс не читает QC-папку владельца."""

import argparse
import os
from pathlib import Path
import sqlite3
import sys
import zipfile

from . import archive, store
from .store import check, audit, transaction


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    ops = p.add_subparsers(dest="action", required=True)
    coordinator = ops.add_parser(
        "coordinator", help="выдать одноразовый код координатора"
    )
    coordinator.add_argument("--code", required=True)
    imp = ops.add_parser("import-release")
    imp.add_argument("archive", type=Path)
    imp.add_argument("--sha256", required=True)
    for name in ("backup", "restore", "export"):
        ops.add_parser(name).add_argument("path", type=Path)
    ops.add_parser("close-study")
    ops.add_parser("revoke-call").add_argument("alias")
    release = ops.add_parser(
        "enable-call", help="повторно разрешить проверенный допуск после восстановления"
    )
    release.add_argument("alias")
    release.add_argument("--release-sha256", required=True)
    ops.add_parser("enable-expert").add_argument("code")
    ops.add_parser("audit")
    ops.add_parser("serve", help="локальный тестовый сервер")
    args = p.parse_args()
    s = store.Settings.load()
    if args.action == "restore":
        archive.restore(s, args.path)
        print(
            "Копия восстановлена. Все приглашения, сеансы и доступ к аудио отключены."
        )
        return
    store.initialize(s)
    if args.action == "import-release":
        print(store.import_release(s, args.archive, args.sha256))
        return
    if args.action == "backup":
        archive.backup(s, args.path)
        print(archive.file_hash(args.path))
        return
    if args.action == "serve":
        from urllib.parse import urlsplit
        from .app import create_app

        check(
            s.deployment == "local" and s.origin.startswith("http://"),
            "Для сети используйте Compose с TLS",
        )
        create_app().run(
            host="127.0.0.1", port=urlsplit(s.origin).port or 80, debug=False
        )
        return
    with transaction(s) as db:
        if args.action == "coordinator":
            check(store.valid_code(args.code), "Неверный код координатора")
            existing = db.execute(
                "SELECT role FROM people WHERE code=?", (args.code,)
            ).fetchone()
            check(
                not existing or existing[0] == "coordinator",
                "Этот код принадлежит эксперту",
            )
            db.execute(
                "INSERT INTO people(code,role) VALUES(?,'coordinator') ON CONFLICT(code) DO UPDATE SET active=1",
                (args.code,),
            )
            invite = store.invite(db, args.code)
            audit(db, "operator", "coordinator_invite", args.code)
            print(invite)
        elif args.action == "close-study":
            db.execute("UPDATE instance SET closed=1")
            db.execute("DELETE FROM invites")
            db.execute("DELETE FROM sessions")
            db.execute("UPDATE calls SET enabled=0")
            audit(db, "operator", "close_study")
        elif args.action in ("revoke-call", "enable-call"):
            c = store.get_call(db, args.alias)
            enable = args.action == "enable-call"
            if enable:
                check(
                    not db.execute("SELECT closed FROM instance").fetchone()[0]
                    and c["release_sha256"] == args.release_sha256
                    and c["expires"] > store.now(),
                    "Проверьте сроки и основания доступа",
                )
            db.execute("UPDATE calls SET enabled=? WHERE id=?", (enable, args.alias))
            audit(db, "operator", args.action, args.alias)
        elif args.action == "enable-expert":
            check(
                not db.execute("SELECT closed FROM instance").fetchone()[0]
                and db.execute(
                    "UPDATE people SET active=1 WHERE code=? AND role='expert'",
                    (args.code,),
                ).rowcount,
                "Проверьте код эксперта и состояние исследования",
            )
            audit(db, "operator", "enable_expert", args.code)
        elif args.action == "audit":
            for row in db.execute("SELECT * FROM audit ORDER BY seq"):
                print(store.encoded(dict(row)))
        elif args.action == "export":
            archive.create_once(
                args.path,
                lambda path: path.write_bytes(
                    archive.research_export(db, "operator").getvalue()
                ),
            )
            print(args.path)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, zipfile.BadZipFile) as e:
        print("Ошибка:", e, file=sys.stderr)
        sys.exit(1)
