"""Только изолированный локальный стенд. Никаких путей к исследовательским входам."""

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile

from . import archive, store, transfer
from .store import check

SITE = "windows-tech-v1"
ORIGIN = "http://127.0.0.1:8789"
EXPERTS = ["E01", "E02"]


def local():
    s = store.Settings.load()
    check(
        s.fixture and s.site == SITE and s.deployment == "local" and s.origin == ORIGIN,
        "Нужен изолированный режим windows-tech-v1",
    )
    return s


def inspect(s, *, restored=False):
    expected = hashlib.sha256(transfer.fixture_wav()).hexdigest()
    with store.transaction(s, False) as db:
        calls = list(db.execute("SELECT id FROM calls"))
        check(len(calls) == 1, "Требуется одна техническая запись")
        call = store.get_call(db, calls[0][0])
        check(
            call["source"] == "fixture"
            and call["call_id"] == "TECH-01"
            and call["experts"] == EXPERTS
            and call["media_sha256"] == expected
            and call["duration"] == 8
            and archive.file_hash(s.home / "media" / (expected + ".wav")) == expected,
            "Нарушена целостность стенда",
        )
        if restored:
            check(
                not db.execute("SELECT * FROM sessions").fetchone()
                and not db.execute("SELECT * FROM invites").fetchone()
                and not db.execute("SELECT * FROM people WHERE active").fetchone()
                and not call["enabled"],
                "Доступ после восстановления не закрыт",
            )
        return {
            "fixture": True,
            "duration": 8,
            "enabled": call["enabled"] and call["expires"] > store.now(),
            "coordinator": bool(
                db.execute("SELECT 1 FROM people WHERE role='coordinator'").fetchone()
            ),
            "primary_count": db.execute(
                "SELECT COUNT(*) FROM primary_forms"
            ).fetchone()[0],
            "decision_count": db.execute("SELECT COUNT(*) FROM decisions").fetchone()[
                0
            ],
            "test_restore": restored,
        }


def ensure(s):
    store.initialize(s)
    with store.transaction(s, False) as db:
        exists = bool(db.execute("SELECT 1 FROM calls").fetchone())
    if not exists:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stand.zip"
            digest = transfer.fixture(path, s.site, EXPERTS)
            store.import_release(s, path, digest)
    return inspect(s)


def test_restore(s, path, expected):
    check(archive.file_hash(path) == expected, "Не совпадает SHA-256 копии")
    with tempfile.TemporaryDirectory(dir=s.home) as stage:
        fresh = replace(s, home=Path(stage) / "isolated")
        archive.restore(fresh, path)
        report = inspect(fresh, restored=True)
        with store.transaction(fresh, False) as db:
            check(db.execute("PRAGMA foreign_key_check").fetchone() is None, "Связи БД")
        return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("ensure")
    sub.add_parser("status")
    v = sub.add_parser("check-backup")
    v.add_argument("archive", type=Path)
    v.add_argument("digest")
    args = p.parse_args()
    settings = local()
    if args.action == "ensure":
        result = ensure(settings)
    elif args.action == "status":
        result = inspect(settings)
    else:
        result = test_restore(settings, args.archive, args.digest)
    print(json.dumps(result, sort_keys=True))
