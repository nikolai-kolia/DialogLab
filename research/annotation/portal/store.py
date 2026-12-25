"""Локальное состояние одной площадки исследования; все записи проходят транзакцию."""

from contextlib import contextmanager, closing
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import urlsplit


class Problem(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def check(condition, message, status=400):
    if not condition:
        raise Problem(message, status)


def encoded(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def now():
    return int(time.time())


@dataclass(frozen=True)
class Settings:
    home: Path
    origin: str
    deployment: str
    site: str
    fixture: bool

    @classmethod
    def load(cls):
        home = Path(
            os.environ.get(
                "PORTAL_HOME",
                Path(__file__).resolve().parents[1] / "private/expert-web",
            )
        ).resolve()
        origin = os.environ.get("PORTAL_ORIGIN", "http://127.0.0.1:8780").rstrip("/")
        url = urlsplit(origin)
        deployment = os.environ.get("PORTAL_DEPLOYMENT", "local")
        site = os.environ.get("PORTAL_SITE", "local")
        fixture = os.environ.get("PORTAL_FIXTURE", "0")
        check(
            deployment in ("local", "vps")
            and fixture in ("0", "1")
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", site),
            "Проверьте конфигурацию площадки",
        )
        check(
            url.hostname
            and not url.username
            and not url.password
            and not (url.path or url.query or url.fragment)
            and (
                url.scheme == "https"
                or (
                    url.scheme == "http"
                    and deployment == "local"
                    and url.hostname in ("127.0.0.1", "localhost", "::1")
                )
            ),
            "Для сетевого размещения нужен точный HTTPS origin",
        )
        check(
            fixture == "0" or deployment == "local",
            "Технический режим разрешён только на локальной площадке",
        )
        return cls(home, origin, deployment, site, fixture == "1")

    @property
    def db(self):
        return self.home / "portal.sqlite3"


SCHEMA = """
CREATE TABLE IF NOT EXISTS instance(id INTEGER PRIMARY KEY CHECK(id=1),site TEXT, deployment TEXT,fixture INTEGER,closed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS people(code TEXT PRIMARY KEY,role TEXT NOT NULL CHECK(role in ('coordinator','expert')),active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS invites(digest TEXT PRIMARY KEY, person TEXT UNIQUE NOT NULL REFERENCES people(code), expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY, person TEXT NOT NULL REFERENCES people(code), expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS login_limits(peer TEXT PRIMARY KEY, since INTEGER, failures INTEGER);
CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, source TEXT NOT NULL, original TEXT NOT NULL, original_group TEXT NOT NULL, group_alias TEXT NOT NULL,
    release_hash TEXT UNIQUE NOT NULL, details TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, locked INTEGER NOT NULL DEFAULT 0, UNIQUE(source, original));
CREATE INDEX IF NOT EXISTS call_groups ON calls(source,original_group);
CREATE TABLE IF NOT EXISTS grants(call TEXT NOT NULL REFERENCES calls(id),expert TEXT NOT NULL,expires INTEGER NOT NULL,PRIMARY KEY(call,expert));
CREATE TABLE IF NOT EXISTS tasks(call TEXT NOT NULL REFERENCES calls(id),expert TEXT NOT NULL REFERENCES people(code),active INTEGER NOT NULL DEFAULT 1,
    revision INTEGER NOT NULL DEFAULT 0,draft TEXT,package BLOB NOT NULL,PRIMARY KEY(call,expert),FOREIGN KEY(call,expert) REFERENCES grants(call,expert));
CREATE TABLE IF NOT EXISTS workspaces(call TEXT NOT NULL,expert TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(call,expert),
    FOREIGN KEY(call,expert) REFERENCES tasks(call,expert));
CREATE TABLE IF NOT EXISTS primary_forms(call TEXT NOT NULL,expert TEXT NOT NULL,form BLOB NOT NULL,package BLOB NOT NULL,PRIMARY KEY(call,expert),
    FOREIGN KEY(call,expert) REFERENCES tasks(call,expert));
CREATE TABLE IF NOT EXISTS decisions(call TEXT PRIMARY KEY REFERENCES calls(id), document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY, at INTEGER NOT NULL,actor TEXT NOT NULL,action TEXT NOT NULL,subject TEXT NOT NULL);
"""


def connect(path):
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(s):
    os.umask(0o077)
    s.home.mkdir(parents=True, mode=0o700, exist_ok=True)
    (s.home / "media").mkdir(mode=0o700, exist_ok=True)
    with closing(connect(s.db)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        for table in ("primary_forms", "decisions", "audit"):
            for action in ("UPDATE", "DELETE"):
                db.execute(
                    f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable'); END"
                )
        db.execute(
            "INSERT OR IGNORE INTO instance(id,site,deployment,fixture) VALUES(1,?,?,?)",
            (s.site, s.deployment, s.fixture),
        )
        row = db.execute("SELECT site,deployment,fixture FROM instance").fetchone()
        check(
            tuple(row) == (s.site, s.deployment, s.fixture),
            "Площадка или режим отличаются от базы исследования",
        )
    return s


@contextmanager
def transaction(s, write=True):
    with closing(connect(s.db)) as db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        with db:
            yield db


def audit(db, actor, action, subject=""):
    db.execute(
        "INSERT INTO audit(at,actor,action,subject) VALUES(?,?,?,?)",
        (now(), actor, action, subject),
    )


def valid_code(code):
    return isinstance(code, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", code)


def invite(db, code):
    check(
        not db.execute("SELECT closed FROM instance").fetchone()[0],
        "Исследование закрыто",
        409,
    )
    person = db.execute("SELECT active FROM people WHERE code=?", (code,)).fetchone()
    check(person and person[0], "Получатель отключён или отсутствует", 404)
    forget_access(db, code)
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO invites VALUES(?,?,?)", (digest(token), code, now() + 86400)
    )
    return token


def forget_access(db, code):
    db.execute("DELETE FROM sessions WHERE person=?", (code,))
    db.execute("DELETE FROM invites WHERE person=?", (code,))


def get_call(db, alias):
    row = db.execute("SELECT * FROM calls WHERE id=?", (alias,)).fetchone()
    check(row, "Разговор не найден", 404)
    return {
        **json.loads(row["details"]),
        "alias": alias,
        "group_alias": row["group_alias"],
        "enabled": bool(row["enabled"]),
        "locked": bool(row["locked"]),
        "release_sha256": row["release_hash"],
    }


def import_release(settings, archive, expected):
    from .transfer import unpack_release
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=settings.home) as stage:
        data, audio = unpack_release(
            Path(archive), expected, settings.deployment, settings.site, Path(stage)
        )
        check(
            (data["source"] == "fixture") == settings.fixture,
            "Режим исследования отличается от типа материала",
        )
        target = settings.home / "media" / (data["media_sha256"] + ".wav")
        with transaction(settings) as db:
            check(
                not db.execute("SELECT closed FROM instance").fetchone()[0],
                "Исследование закрыто",
                409,
            )
            old = db.execute(
                "SELECT id,release_hash FROM calls WHERE source=? AND original=?",
                (data["source"], data["call_id"]),
            ).fetchone()
            if old:
                check(
                    old["release_hash"] == expected,
                    "Для этого ID уже зарегистрирована другая поставка",
                    409,
                )
                return old["id"]
            group = db.execute(
                "SELECT group_alias FROM calls WHERE source=? AND original_group=? LIMIT 1",
                (data["source"], data["case_group"]),
            ).fetchone()
            alias = "C" + secrets.token_hex(8)
            group_alias = group[0] if group else "G" + secrets.token_hex(8)
            # Completed deliveries are installed before COMMIT so readers cannot see a missing WAV.
            if target.exists():
                with target.open("rb") as f:
                    check(
                        hashlib.file_digest(f, "sha256").hexdigest()
                        == data["media_sha256"],
                        "Повреждена существующая копия",
                    )
            else:
                audio.replace(target)
            db.execute(
                "INSERT INTO calls(id,source,original,original_group,group_alias,release_hash,details) VALUES(?,?,?,?,?,?,?)",
                (
                    alias,
                    data["source"],
                    data["call_id"],
                    data["case_group"],
                    group_alias,
                    expected,
                    encoded(data),
                ),
            )
            db.executemany(
                "INSERT INTO grants VALUES(?,?,?)",
                [(alias, e, data["expires"]) for e in data["experts"]],
            )
            audit(db, "operator", "import", alias)
            return alias


def assignments(db, alias):
    return list(
        db.execute(
            """SELECT t.expert,t.active,t.revision,
        CASE WHEN f.form IS NOT NULL THEN 'final' WHEN t.draft IS NOT NULL THEN 'draft' ELSE 'assigned' END AS status
        FROM tasks t LEFT JOIN primary_forms f ON f.call=t.call AND f.expert=t.expert
        WHERE t.call=? AND (t.active OR f.form IS NOT NULL) ORDER BY t.expert""",
            (alias,),
        )
    )


def may_reveal(rows):
    return len(rows) >= 2 and all(r["status"] == "final" for r in rows)


def primary_data(db, alias):
    return db.execute(
        "SELECT expert,form,package FROM primary_forms WHERE call=? ORDER BY expert",
        (alias,),
    ).fetchall()


def lock_case(db, alias, actor):
    if db.execute(
        "UPDATE calls SET locked=1 WHERE id=? AND locked=0", (alias,)
    ).rowcount:
        audit(db, actor, "disclose", alias)
