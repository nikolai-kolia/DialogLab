"""Локальное рабочее место владельца данных. Аудио и исправления обслуживаются только через loopback."""

import argparse
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sqlite3
import qc
import sys
import wave
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from intake import ROOT, load_batch, require, sha

ROLES = ("unknown", "seller", "client", "other")
MODES = ("auto", "two")
MAX_BODY = 2_000_000


def load_source(batch, receipt_hash, row, edits, *, analysis_dir=None):
    cid = row["call_id"]
    if analysis_dir is None:
        analysis_dir = ROOT / "data/interim/shevelev" / batch.name / "analysis"
    path = analysis_dir / (cid + ".json")
    analysis = json.loads(path.read_bytes())
    require(
        analysis["call_id"] == cid
        and analysis["source_sha256"] == row["sha256"]
        and analysis["input_receipt"] == receipt_hash,
        "Чужая версия анализа",
    )
    require(
        analysis["versions"]["clustering_modes"] == [-1, 2],
        "Нужен прогон --compare-clusters",
    )
    parts = []
    draft = []
    for e, p in zip(edits, analysis["parts"], strict=True):
        number = int(e["segment"])
        begin = round(int(e["clip_start_frame"]) * 1000 / row["sample_rate_hz"])
        end = round(int(e["clip_end_frame_exclusive"]) * 1000 / row["sample_rate_hz"])
        require(
            p["segment"] == number
            and p["clip_offset_frame"] == int(e["clip_start_frame"]),
            "Неверная монтажная карта",
        )

        def position(t):
            return max(begin, min(end, begin + round(t * 1000)))

        clusters = {}
        for mode, field in [("auto", "anonymous_clusters"), ("two", "two_clusters")]:
            clusters[mode] = [
                {
                    "start": position(v["start_s"]),
                    "end": position(v["end_s"]),
                    "cluster": str(v["cluster"]),
                }
                for v in (p[field] or [])
                if position(v["start_s"]) < position(v["end_s"])
            ]
        original = [
            {
                "start": position(w["start_s"]),
                "end": position(w["end_s"]),
                "text": w["text"],
            }
            for w in p["asr_windows"]
            if position(w["start_s"]) < position(w["end_s"])
        ]
        parts.append(
            dict(
                number=number,
                start=begin,
                end=end,
                clusters=clusters,
                asr=original,
                excluded=p["timing_policy"] == "excluded_speed",
            )
        )
        draft.append(
            dict(
                number=number,
                mode="auto",
                cluster_roles={
                    mode: {v["cluster"]: "unknown" for v in clusters[mode]}
                    for mode in MODES
                },
                turns=[dict(w, role="unknown") for w in original],
            )
        )
    source = dict(
        id=cid,
        group=row["case_group"],
        duration_s=row["duration_s"],
        context=row["path"].startswith("context/"),
        sha256=row["sha256"],
        analysis_sha256=sha(path),
        batch=batch.name,
        receipt_sha256=receipt_hash,
        manifest_sha256=sha(batch / "metadata/manifest.json"),
        parts=parts,
    )
    return source, draft


def validate(parts, source):
    require(
        type(parts) is list and len(parts) == len(source["parts"]),
        "Состав интервалов изменён",
    )
    for edit, part in zip(parts, source["parts"], strict=True):
        require(
            isinstance(edit, dict)
            and set(edit) == {"number", "mode", "cluster_roles", "turns"}
            and type(edit["number"]) is int
            and edit["number"] == part["number"]
            and edit["mode"] in MODES,
            "Неверный интервал или режим",
        )
        maps = edit["cluster_roles"]
        require(
            isinstance(maps, dict) and set(maps) == set(MODES), "Справочник кластеров"
        )
        for mode, values in maps.items():
            require(
                isinstance(values, dict)
                and set(values) == {c["cluster"] for c in part["clusters"][mode]}
                and all(v in ROLES for v in values.values()),
                "Неверные кластеры или роли",
            )
        require(
            type(edit["turns"]) is list and len(edit["turns"]) <= 3000, "Число реплик"
        )
        for turn in edit["turns"]:
            require(
                isinstance(turn, dict)
                and set(turn)
                in (
                    {"start", "end", "role", "text"},
                    {"start", "end", "role", "text", "flags"},
                )
                and isinstance(turn.get("flags", []), list)
                and all(
                    isinstance(v, str) and v in qc.FLAGS for v in turn.get("flags", [])
                )
                and len(turn.get("flags", [])) == len(set(turn.get("flags", [])))
                and type(turn["start"]) is int
                and type(turn["end"]) is int
                and part["start"] <= turn["start"] < turn["end"] <= part["end"],
                "Границы реплики вне монтажного интервала",
            )
            require(
                turn["role"] in ROLES
                and type(turn["text"]) is str
                and len(turn["text"]) <= 10000,
                "Неверная роль или текст",
            )


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS revisions (source TEXT NOT NULL, rev INTEGER NOT NULL, saved TEXT NOT NULL, parts TEXT NOT NULL, PRIMARY KEY(source,rev))"
            )

            db.execute(
                "CREATE TABLE IF NOT EXISTS qc_events (seq INTEGER PRIMARY KEY, source TEXT NOT NULL, event TEXT NOT NULL)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS qc_source ON qc_events(source,seq)")

    def read(self, source, initial):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN")
            events = qc.history(db, source["analysis_sha256"])
            row = db.execute(
                "SELECT rev,saved,parts FROM revisions WHERE source=? ORDER BY rev DESC LIMIT 1",
                (source["analysis_sha256"],),
            ).fetchone()
        if row:
            return dict(
                revision=row[0], saved=row[1], parts=json.loads(row[2]), events=events
            )
        return dict(revision=0, saved=None, parts=deepcopy(initial), events=events)

    def save(self, source, data):
        require(
            isinstance(data, dict)
            and set(data) == {"analysis_sha256", "revision", "parts"}
            and data["analysis_sha256"] == source["analysis_sha256"]
            and type(data["revision"]) is int,
            "Чужая версия файла или анализа",
        )
        validate(data["parts"], source)
        key = source["analysis_sha256"]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                "SELECT coalesce(max(rev),0) FROM revisions WHERE source=?", (key,)
            ).fetchone()[0]
            if current != data["revision"]:
                raise Conflict(
                    "Сохранена более новая версия. Скачайте свой черновик и откройте звонок заново."
                )
            require(
                qc.current(qc.history(db, key), current) == "pending",
                "Сначала переоткройте ручную проверку",
            )
            now = datetime.now(timezone.utc).isoformat()
            db.execute(
                "INSERT INTO revisions VALUES(?,?,?,?)",
                (key, current + 1, now, json.dumps(data["parts"], ensure_ascii=False)),
            )
        return dict(revision=current + 1, saved=now)

    def transition(self, source, initial, data):
        key = source["analysis_sha256"]
        require(
            isinstance(data, dict)
            and data.get("analysis_sha256") == key
            and type(data.get("revision")) is int,
            "Чужая версия QC",
        )
        step = data.get("step")
        now = datetime.now(timezone.utc).isoformat()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT rev,parts FROM revisions WHERE source=? ORDER BY rev DESC LIMIT 1",
                (key,),
            ).fetchone()
            rev = row[0] if row else 0
            events = qc.history(db, key)
            state = qc.current(events, rev)
            if rev != data["revision"] or state != data.get("from"):
                raise Conflict("Состояние уже изменено. Откройте запись заново.")
            require(
                step in qc.STEPS
                and (
                    (step == "pending" and state != "pending")
                    or list(qc.STEPS).index(step) == list(qc.STEPS).index(state) + 1
                ),
                "Нарушена последовательность проверки",
            )
            proof = qc.evidence_for(
                step,
                data.get("file"),
                data.get("scope"),
                self.path.parent / "evidence",
                source["sha256"],
            )
            if step == "deidentified":
                try:
                    with wave.open(
                        str(self.path.parent / "evidence" / proof["file"])
                    ) as w:
                        require(
                            w.getsampwidth() == 2
                            and w.getnchannels() in (1, 2)
                            and w.getcomptype() == "NONE"
                            and abs(
                                w.getnframes() / w.getframerate() - source["duration_s"]
                            )
                            <= 1 / w.getframerate(),
                            "Нужна обезличенная PCM16 WAV с прежней шкалой времени",
                        )
                except (wave.Error, EOFError) as err:
                    raise ValueError("Не удалось прочитать обезличенный WAV") from err
            if step == "expert":
                proof["authorized_experts"] = qc.experts(data.get("authorized_experts"))
                copy = next(
                    e["evidence"]
                    for e in reversed(events)
                    if e["revision"] == rev and e["step"] == "deidentified"
                )
                require(
                    qc.evidence_for(
                        "deidentified",
                        copy["file"],
                        copy["scope"],
                        self.path.parent / "evidence",
                        source["sha256"],
                    )
                    == copy
                    and proof["sha256"] != copy["sha256"],
                    "Проверьте обезличенную копию и отдельное основание прав",
                )
            if not row or step == "pending":
                rev += 1
                db.execute(
                    "INSERT INTO revisions VALUES(?,?,?,?)",
                    (
                        key,
                        rev,
                        now,
                        row[1] if row else json.dumps(initial, ensure_ascii=False),
                    ),
                )
            event = qc.review_event(
                step, rev, data.get("reviewer"), data.get("confirmed"), now, proof
            )
            db.execute(
                "INSERT INTO qc_events(source,event) VALUES(?,?)",
                (key, json.dumps(event, ensure_ascii=False)),
            )
        return self.read(source, initial)

    def progress(self, sources):
        return {
            cid: {
                "step": qc.current(draft["events"], draft["revision"]),
                "revision": draft["revision"],
            }
            for cid, (source, initial) in sources.items()
            for draft in [self.read(source, initial)]
        }


def make_export(source, draft):
    return {
        "format": "DialogLab-QC-2",
        "call_id": source["id"],
        "case_group": source["group"],
        "source_sha256": source["sha256"],
        "analysis_sha256": source["analysis_sha256"],
        "batch": source.get("batch"),
        "manifest_sha256": source.get("manifest_sha256"),
        "receipt_sha256": source.get("receipt_sha256"),
        "base_revision": draft["revision"],
        "unsaved_changes": False,
        "saved": draft["saved"],
        "time_unit": "ms_from_clip_start",
        "parts": draft["parts"],
        "qc_state": qc.current(draft["events"], draft["revision"]),
        "events": draft["events"],
        "expert_clearance": qc.clearance(
            source["sha256"], draft["events"], draft["revision"]
        ),
    }


def validate_export(result, source):
    expected = make_export(
        source, {"revision": 0, "saved": None, "parts": [], "events": []}
    )
    require(
        isinstance(result, dict) and set(result) == set(expected),
        "Неверный формат экспорта",
    )
    for k in (
        "format",
        "call_id",
        "case_group",
        "source_sha256",
        "analysis_sha256",
        "batch",
        "manifest_sha256",
        "receipt_sha256",
        "time_unit",
    ):
        require(result[k] == expected[k], "Другая запись или версия: " + k)
    require(
        result["unsaved_changes"] is False
        and type(result["base_revision"]) is int
        and result["base_revision"] >= 0,
        "Экспорт не сохранён",
    )
    if result["base_revision"]:
        require(
            datetime.fromisoformat(result["saved"]).tzinfo is not None,
            "Дата сохранения",
        )
    else:
        require(result["saved"] is None, "Лишняя дата сохранения")
    validate(result["parts"], source)
    qc.validate_history(result["events"], result["base_revision"])
    require(
        result["qc_state"] == qc.current(result["events"], result["base_revision"]),
        "Статус расходится с журналом",
    )

    require(
        result["expert_clearance"]
        == qc.clearance(source["sha256"], result["events"], result["base_revision"]),
        "Допуск расходится с подтверждениями",
    )


def handler_for(sources, media, store):
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def local(self):
            return self.headers.get("Host") in {
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            }

        def reply(self, status, body, mime="application/json; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; connect-src 'self'; style-src 'self'; media-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def as_json(self, obj, status=200):
            self.reply(status, json.dumps(obj, ensure_ascii=False).encode())

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not self.local():
                return self.send_error(403)
            route = urlsplit(self.path).path
            assets = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/editor.js": ("editor.js", "text/javascript; charset=utf-8"),
                "/editor.css": ("editor.css", "text/css; charset=utf-8"),
            }
            if route in assets:
                name, mime = assets[route]
                return self.reply(200, (HERE / name).read_bytes(), mime)
            if route == "/api/index":
                return self.as_json(
                    dict(
                        calls=list(sources),
                        token=token,
                        steps=qc.STEPS,
                        progress=store.progress(sources),
                    )
                )
            parts = route.split("/")
            if (
                len(parts) == 4
                and parts[1:3] == ["api", "call"]
                and parts[3] in sources
            ):
                source, initial = sources[parts[3]]
                return self.as_json(
                    dict(source=source, draft=store.read(source, initial))
                )
            if (
                len(parts) == 4
                and parts[1:3] == ["api", "export"]
                and parts[3] in sources
            ):
                source, initial = sources[parts[3]]
                return self.as_json(make_export(source, store.read(source, initial)))
            if len(parts) == 3 and parts[1] == "audio" and parts[2] in media:
                return self.audio(media[parts[2]])
            self.send_error(404)

        def audio(self, path):
            size = path.stat().st_size
            start, end = 0, size - 1
            header = self.headers.get("Range")
            if header:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", header)
                if match:
                    start = int(match[1])
                    end = min(int(match[2]), end) if match[2] else end
                if not match or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
            self.send_response(206 if header else 200)
            self.send_header("Content-Type", "audio/flac")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if header:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                with path.open("rb") as f:
                    f.seek(start)
                    remaining = end - start + 1
                    while remaining:
                        block = f.read(min(65536, remaining))
                        if not block:
                            break
                        self.wfile.write(block)
                        remaining -= len(block)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            if (
                not self.local()
                or self.headers.get("Origin")
                != "http://" + self.headers.get("Host", "")
                or self.headers.get("X-Editor-Token") != token
            ):
                return self.send_error(403)
            bits = self.path.split("/")
            if (
                len(bits) != 4
                or bits[1] != "api"
                or bits[2] not in ("call", "qc")
                or bits[3] not in sources
            ):
                return self.send_error(404)
            try:
                require(
                    self.headers.get_content_type() == "application/json", "Нужен JSON"
                )
                size = int(self.headers.get("Content-Length", "0"))
                require(0 < size <= MAX_BODY, "Недопустимый размер запроса")
                data = json.loads(self.rfile.read(size))
                source, initial = sources[bits[3]]
                self.as_json(
                    store.transition(source, initial, data)
                    if bits[2] == "qc"
                    else store.save(source, data)
                )
            except Conflict as e:
                self.as_json({"error": str(e)}, 409)
            except (ValueError, TypeError) as e:
                self.as_json({"error": str(e)}, 400)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--only", nargs="+")
    args = parser.parse_args()
    receipt, rows, edits = load_batch(args.batch)
    ids = args.only or receipt["checked_ids"]
    require(set(ids) <= set(receipt["checked_ids"]), "Неизвестный ID")
    sources = {}
    media = {}
    rh = sha(args.batch / "receipt.json")
    for cid in sorted(ids):
        row = rows[cid]
        path = args.batch / row["path"]
        require(sha(path) == row["sha256"], "Контрольная сумма FLAC")
        sources[cid] = load_source(args.batch, rh, row, edits[cid])
        media[cid] = path
    store = Store(
        ROOT / "data/interim/shevelev" / args.batch.name / "manual/revisions.sqlite3"
    )
    with ThreadingHTTPServer(
        ("127.0.0.1", args.port), handler_for(sources, media, store)
    ) as server:
        print(
            f"Локальный редактор: http://127.0.0.1:{server.server_port}/ ({len(sources)} файлов)",
            flush=True,
        )
        server.serve_forever()


if __name__ == "__main__":
    main()
