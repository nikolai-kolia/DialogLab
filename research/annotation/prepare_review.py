"""Собрать локальный бланк эксперта из его собственной копии разрешённых WAV."""

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import wave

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
            raise ValueError(f'Не совпадает SHA-256 исходной дорожки {call["id"]}')
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with wave.open(str(tracks[0])) as left, wave.open(
            str(tracks[1])
        ) as right, wave.open(str(temp), "wb") as out:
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--expert", required=True, help="Псевдоним эксперта, например E01"
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Открыть доступ на loopback этого компьютера",
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", args.expert):
        parser.error("Используйте код до 32 символов из букв ASCII, цифр, _ и -")
    manifest_path = ROOT / "research/data/data_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rubric = HERE / "rubric.md"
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
    media = PRIVATE / "media"
    media.mkdir(parents=True, exist_ok=True)
    calls = []
    for c in manifest["pilot"]["conversations"]:
        if [a["channel"] for a in c["audio"]] != ["SPEAKER_00", "SPEAKER_01"]:
            raise ValueError("Нарушена схема каналов")
        make_stereo(c, media / (c["id"] + ".wav"))
        calls.append({"id": c["id"], "duration": c["duration_s"]})
    calls.sort(
        key=lambda c: hashlib.sha256((args.expert + ":" + c["id"]).encode()).digest()
    )
    package = {
        "form_version": "S2-prep-1.0",
        "expert": args.expert,
        "source": manifest["version"],
        "manifest_sha256": sha(manifest_path),
        "rubric_sha256": sha(rubric),
        "calls": calls,
        "skills": skills,
        "outcomes": outcomes,
    }
    target = PRIVATE / "forms" / args.expert / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    template = (HERE / "review.html").read_text(encoding="utf-8")
    encoded = json.dumps(package, ensure_ascii=False).replace("<", "\\u003c")
    html, count = re.subn(r"/\*PACKAGE\*/\s*null", lambda _: encoded, template)
    if count != 1:
        raise ValueError("В шаблоне требуется одна точка подстановки параметров")
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=target.parent, delete=False
    ) as f:
        f.write(html)
    Path(f.name).replace(target)
    print(target)
    if args.serve:
        serve(target, media, calls, args.port)


if __name__ == "__main__":
    main()
