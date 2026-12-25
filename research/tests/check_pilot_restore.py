"""Пробное восстановление TECH после двух маршрутов. Требует отдельного имени проекта, хранит историю."""

import argparse
from io import BytesIO
from pathlib import Path
import hashlib
import json
import re
import secrets
import subprocess
from zipfile import ZipFile


def run(project, local_socket):
    assert re.fullmatch("dl-s2tech-(?:compose-qa|browser-[a-f0-9]{8})", project)
    prefix = ["docker"]
    if local_socket:
        prefix.append("--host=unix:///var/run/docker.sock")
    path = (
        Path(__file__).resolve().parents[1] / "annotation/portal/compose.technical.yaml"
    )

    def compose(proj, *args, data=None):
        return subprocess.check_output(
            prefix + ["compose", "-p", proj, "-f", str(path), *args], input=data
        )

    def cli(*args):
        return (
            compose(project, "exec", "-T", "app", "python", "-m", *args)
            .decode()
            .strip()
        )

    meta = json.loads(cli("portal.stand", "status"))
    assert (
        meta["fixture"] and meta["decision_count"] == 1 and meta["primary_count"] == 2
    )
    suffix = secrets.token_hex(5)
    archive_path = "/srv/transfer/TECH-" + suffix + ".zip"
    digest = cli("portal.manage", "backup", archive_path)
    assert re.fullmatch("[a-f0-9]{64}", digest)
    raw = compose(project, "exec", "-T", "app", "cat", archive_path)
    assert hashlib.sha256(raw).hexdigest() == digest
    with ZipFile(BytesIO(raw)) as z:
        assert not z.testzip() and len(z.namelist()) == 3
        assert all(
            hashlib.sha256(z.read(p)).hexdigest() == h
            for p, h in json.loads(z.read("backup.json"))["files"].items()
        )
    assert json.loads(cli("portal.stand", "check-backup", archive_path, digest))[
        "test_restore"
    ]
    test = "dl-s2tech-recovery-" + suffix
    compose(test, "build", "app")
    script = """import sys,hashlib,io,json,tempfile,sqlite3
from pathlib import Path
from zipfile import ZipFile
from portal import archive,stand,store
s=stand.local()
raw=sys.stdin.buffer.read()
assert hashlib.sha256(raw).hexdigest()==sys.argv[1]
src=Path("/srv/transfer/incoming.zip")
with src.open("xb") as f:f.write(raw)
archive.restore(s,src)
info=stand.inspect(s,restored=True)
assert info["primary_count"]==2 and info["decision_count"]==1 and not info["enabled"]
snapshot=sqlite3.connect(":memory:")
with ZipFile(io.BytesIO(raw)) as z:
    dbfile=Path("/tmp/check.sqlite3")
    dbfile.write_bytes(z.read("portal.sqlite3"))
    snapshot=sqlite3.connect(dbfile)
with store.transaction(s,False) as db:
    for name in ("workspaces","primary_forms","decisions","tasks"):
        select=f"SELECT * FROM {name} ORDER BY rowid"
        assert [tuple(r) for r in db.execute(select)]==list(snapshot.execute(select))
    assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    assert db.execute("PRAGMA foreign_key_check").fetchone() is None
print(json.dumps(info))"""
    recovered = compose(
        test,
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "app",
        "python",
        "-c",
        script,
        digest,
        data=raw,
    )
    return dict(
        backup_bytes=len(raw),
        backup_sha256=digest,
        restored=json.loads(recovered),
        before=meta,
        matching_tables=4,
        fresh_project=test,
        original_unmodified=meta == json.loads(cli("portal.stand", "status")),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True)
    p.add_argument("--local-socket", action="store_true")
    args = p.parse_args()
    print(json.dumps(run(args.project, args.local_socket)))
