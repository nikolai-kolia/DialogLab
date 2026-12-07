"""Собрать локальный бланк эксперта из его собственной копии разрешённых WAV."""

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRIVATE = HERE / "private/S2-prep"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def make_stereo(call, target):
    tracks = [ROOT / t["path"] for t in call["audio"]]
    for t, path in zip(call["audio"], tracks, strict=True):
        if sha(path) != t["sha256"]:
            raise ValueError(f"Не совпадает SHA-256 исходной дорожки {call['id']}")
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with (
            wave.open(str(tracks[0])) as left,
            wave.open(str(tracks[1])) as right,
            wave.open(str(temp), "wb") as out,
        ):
            if left.getparams() != right.getparams() or (
                left.getnchannels(),
                left.getsampwidth(),
                left.getframerate(),
            ) != (1, 2, 16000):
                raise ValueError("Ожидалась пара одинаковых моно PCM16 16 кГц")
            if left.getnframes() != round(call["duration_s"] * 16000):
                raise ValueError("Длительность не совпадает с манифестом")
            out.setparams((2, 2, 16000, 0, "NONE", "not compressed"))
            while a := left.readframes(65536):
                b = right.readframes(65536)
                if len(a) != len(b):
                    raise ValueError("Разная длина каналов")
                stereo = bytearray(len(a) * 2)
                stereo[0::4], stereo[1::4] = a[0::2], a[1::2]
                stereo[2::4], stereo[3::4] = b[0::2], b[1::2]
                out.writeframesraw(stereo)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def serve(form, media, calls, port):
    routes = {
        "/": form,
        **{"/media/" + c["id"] + ".wav": media / (c["id"] + ".wav") for c in calls},
    }

    class ReviewHandler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_file(body=False)

        def do_GET(self):
            self.send_file(body=True)

        def send_file(self, body):
            host = self.headers.get("Host", "")
            if host not in {
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            }:
                self.send_error(403)
                return
            path = routes.get(self.path)
            if path is None:
                self.send_error(404)
                return
            size = path.stat().st_size
            start, end = 0, size - 1
            request_range = self.headers.get("Range")
            if request_range:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", request_range)
                if match:
                    start = int(match[1])
                    end = min(int(match[2]), end) if match[2] else end
                if not match or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
            self.send_response(206 if request_range else 200)
            self.send_header(
                "Content-Type",
                "audio/wav" if path.suffix == ".wav" else "text/html; charset=utf-8",
            )
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            if request_range:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if body:
                with path.open("rb") as f:
                    f.seek(start)
                    remaining = end - start + 1
                    try:
                        while remaining:
                            block = f.read(min(remaining, 65536))
                            if not block:
                                break
                            self.wfile.write(block)
                            remaining -= len(block)
                    except (BrokenPipeError, ConnectionResetError):
                        pass  # Плеер прервал передачу при перемотке.

    with ThreadingHTTPServer(("127.0.0.1", port), ReviewHandler) as server:
        print(
            f"Откройте на этом компьютере http://127.0.0.1:{server.server_port}/",
            flush=True,
        )
        server.serve_forever()


def scales(rubric):
    table_rows = [
        line.strip("|").split(" | ")
        for line in rubric.read_text(encoding="utf-8").splitlines()
        if line.startswith("| ")
    ]
    rows = [[cell.strip() for cell in row] for row in table_rows]
    skills = [r for r in rows if re.fullmatch(r"K[1-8]", r[0])]
    outcomes = [r for r in rows if re.fullmatch(r"O[1-6]|ND", r[0])]
    if [r[0] for r in skills] != [f"K{i}" for i in range(1, 9)] or any(
        len(r) != 6 for r in skills
    ):
        raise ValueError("Проверьте структуру таблицы компетенций rubric.md")
    if [r[0] for r in outcomes] != ["O1", "O2", "O3", "O4", "O5", "O6", "ND"] or any(
        len(r) != 3 for r in outcomes
    ):
        raise ValueError("Проверьте структуру таблицы исходов rubric.md")
    return skills, outcomes


def alias_key():
    keyfile = PRIVATE / "blind-key"
    PRIVATE.mkdir(parents=True, exist_ok=True)
    # link() makes a fully written key visible atomically to concurrent invocations.
    with NamedTemporaryFile(dir=PRIVATE) as f:
        f.write(secrets.token_bytes(32))
        f.flush()
        try:
            os.link(f.name, keyfile)
        except FileExistsError:
            pass
    key = keyfile.read_bytes()
    if len(key) != 32:
        raise ValueError("Неверная длина ключа псевдонимизации")
    return key


def blind(key, kind, value):
    return kind + hmac.new(key, value.encode(), hashlib.sha256).hexdigest()[:14]


def checked_copy(clearances, cid, src_sha, duration, expert, target):
    entry = clearances.get(cid, {})
    if not (
        entry.get("human_reviewed") is True
        and entry.get("audio_pii_cleared") is True
        and isinstance(entry.get("permission_ref"), str)
        and entry["permission_ref"].strip()
        and isinstance(entry.get("authorized_experts"), list)
        and expert in entry.get("authorized_experts", [])
        and entry.get("source_sha256") == src_sha
    ):
        raise ValueError(
            f"{cid}: требуется ручная проверка, допуск конкретного эксперта и основание доступа"
        )
    path = (PRIVATE / entry["review_wav"]).resolve()
    if (
        not path.is_relative_to(PRIVATE.resolve())
        or sha(path) != entry["review_sha256"]
    ):
        raise ValueError("Копия не соответствует допуску")
    with wave.open(str(path)) as w:
        if (
            w.getnchannels() not in (1, 2)
            or w.getsampwidth() != 2
            or w.getcomptype() != "NONE"
            or abs(w.getnframes() / w.getframerate() - duration) > 1 / w.getframerate()
        ):
            raise ValueError("Экспертная копия должна сохранить шкалу времени PCM WAV")
    shutil.copyfile(path, target)


def make_package(args):
    source = args.source
    if source == "shevelev" and (not args.batch or args.rubric_version == "1.0"):
        raise ValueError("Для Shevelev нужен --batch и межкорпусная рубрика 1.1")
    rubric = HERE / (
        "rubric.md" if args.rubric_version == "1.1" else "versions/rubric-1.0.md"
    )
    skills, outcomes = scales(rubric)
    key = alias_key()
    clearances = {}
    if args.clearance:
        clear_path = args.clearance.resolve()
        if not clear_path.is_relative_to(PRIVATE.resolve()):
            raise ValueError("Допуски хранятся в закрытой папке разметки")
        clearances = json.loads(clear_path.read_bytes())
    if source == "shevelev":
        sys.path.insert(0, str(ROOT / "research/intake/shevelev"))
        from intake import load_batch

        receipt, allrows, _ = load_batch(args.batch)
        available = set(receipt["checked_ids"])
        if args.case_group:
            all_group = {
                r["call_id"]
                for r in allrows.values()
                if r["case_group"] in args.case_group and r["path"].startswith("calls/")
            }
            if not all_group <= available:
                raise ValueError("Для группы отсутствуют необходимые контакты")
        rows = [
            {
                "id": cid,
                "group": r["case_group"],
                "duration": r["duration_s"],
                "order": r["source_ranges_s"][0][0],
                "raw": r,
            }
            for cid, r in allrows.items()
            if cid in available and r["path"].startswith("calls/")
        ]
        manifest_path = args.batch / "metadata/manifest.json"
        roles = [
            ["first", "Первый вступивший в переговоры голос"],
            ["other", "Другой голос переговоров"],
            ["unclear", "Роль неразличима"],
        ]
    else:
        manifest_path = ROOT / "research/data/data_manifest.json"
        rows = [
            {
                "id": c["id"],
                "group": c["id"],
                "duration": c["duration_s"],
                "order": 0,
                "raw": c,
            }
            for c in json.loads(manifest_path.read_bytes())["pilot"]["conversations"]
        ]
        roles = [
            ["0", "Левый · канал 0"],
            ["1", "Правый · канал 1"],
            ["unclear", "Роль неразличима"],
        ]
    if args.call:
        if set(args.call) - {r["id"] for r in rows}:
            raise ValueError("Недоступный ID")
        rows = [r for r in rows if r["id"] in args.call]
    if args.case_group:
        if set(args.case_group) - {r["group"] for r in rows}:
            raise ValueError("Недоступная группа")
        rows = [r for r in rows if r["group"] in args.case_group]
    if not rows:
        raise ValueError("Нет доступных основных контактов")
    if source == "shevelev" and not args.internal_preview and not clearances:
        raise ValueError("Нет допуска к передаче материалов экспертам")
    mode = "internal_preview" if args.internal_preview else "independent"

    def group_order(row):
        return blind(key, "G", args.expert + source + row["group"])

    rows.sort(key=lambda r: (group_order(r), r["order"], r["id"]))
    work = PRIVATE / "packages"
    work.mkdir(exist_ok=True)
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=work) as tmp:
        stage = Path(tmp) / "bundle"
        media = stage / "media"
        media.mkdir(parents=True)
        calls = []
        media_hash = {}
        mapping = {}
        positions = {}
        for r in rows:
            cid = r["id"]
            raw = r["raw"]
            aid = blind(key, "C", source + cid)
            group = blind(key, "G", source + r["group"])
            dst = media / (aid + ".wav")
            if source == "infobay":
                if [t["channel"] for t in raw["audio"]] != ["SPEAKER_00", "SPEAKER_01"]:
                    raise ValueError("Неверные каналы")
                make_stereo(raw, dst)
            elif args.internal_preview:
                path = args.batch / raw["path"]
                if sha(path) != raw["sha256"]:
                    raise ValueError("Изменён FLAC")
                subprocess.run(
                    [
                        "ffmpeg",
                        "-nostdin",
                        "-v",
                        "error",
                        "-xerror",
                        "-i",
                        str(path),
                        "-map",
                        "0:a:0",
                        "-map_metadata",
                        "-1",
                        "-c:a",
                        "pcm_s16le",
                        str(dst),
                    ],
                    check=True,
                )
            else:
                checked_copy(
                    clearances, cid, raw["sha256"], r["duration"], args.expert, dst
                )
            media_hash[aid] = sha(dst)
            mapping[aid] = cid
            positions[group] = positions.get(group, 0) + 1
            calls.append(
                {
                    "id": aid,
                    "group": group,
                    "contact": positions[group],
                    "duration": r["duration"],
                }
            )
        assignment = hashlib.sha256(
            json.dumps(
                [
                    source,
                    args.rubric_version,
                    mode,
                    sorted(calls, key=lambda c: c["id"]),
                    media_hash,
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()
        package = {
            "form_version": "S2-review-1.1",
            "expert": args.expert,
            "source": source,
            "mode": mode,
            "assignment_sha256": assignment,
            "rubric_version": args.rubric_version,
            "manifest_sha256": sha(manifest_path),
            "rubric_sha256": sha(rubric),
            "calls": calls,
            "roles": roles,
            "skills": skills,
            "outcomes": outcomes,
        }
        template = (HERE / "review.html").read_text(encoding="utf-8")
        encoded = json.dumps(package, ensure_ascii=False).replace("<", "\\u003c")
        html, count = re.subn(r"/\*PACKAGE\*/\s*null", lambda _: encoded, template)
        if count != 1:
            raise ValueError("Не найдена точка подстановки")
        (stage / "index.html").write_text(html, encoding="utf-8")
        (stage / "assignment.json").write_text(
            json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        vault = PRIVATE / "coordinator"
        vault.mkdir(exist_ok=True)
        with NamedTemporaryFile(
            dir=vault, mode="w", encoding="utf-8", delete=False
        ) as tmpmap:
            json.dump(mapping, tmpmap, ensure_ascii=False, sort_keys=True)
        Path(tmpmap.name).replace(vault / (assignment + ".json"))
        target = (
            work / args.expert / (assignment + "-" + sha(stage / "index.html")[:12])
        )
        target.parent.mkdir(exist_ok=True)
        import errno

        try:
            stage.rename(target)
        except OSError as err:
            if err.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                raise
            if any(
                sha(p) != sha(target / p.relative_to(stage))
                for p in stage.rglob("*")
                if p.is_file()
            ):
                raise ValueError("Повреждён существующий пакет")
    return target, calls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expert", required=True)
    parser.add_argument("--source", choices=["infobay", "shevelev"], default="infobay")
    parser.add_argument("--batch", type=Path)
    parser.add_argument("--rubric-version", choices=["1.0", "1.1"], default="1.1")
    selector = parser.add_mutually_exclusive_group()
    selector.add_argument("--call", nargs="+")
    selector.add_argument("--case-group", nargs="+")
    parser.add_argument("--clearance", type=Path)
    parser.add_argument("--internal-preview", action="store_true")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", args.expert):
        parser.error("Неверный псевдоним")
    target, calls = make_package(args)
    print(target / "index.html", flush=True)
    if args.serve:
        serve(target / "index.html", target / "media", calls, args.port)


if __name__ == "__main__":
    main()
