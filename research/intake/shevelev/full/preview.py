"""Loopback-only preview of the released queue. No directory listing, writes or uploads."""

import argparse
import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def handler(path, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if (
                self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                or not self.path.startswith(token)
                or self.headers.get("Sec-Fetch-Site")
                not in ("same-origin", None, "none")
            ):
                return self.send_error(404)
            name = self.path[len(token) :]
            if not re.fullmatch(
                r"(?:start|index|reference)\.html|audio/T\d\d\.flac", name
            ):
                return self.send_error(404)
            file = path / name
            if not file.is_file() or file.resolve().parent not in (
                path,
                path / "audio",
            ):
                return self.send_error(404)
            size = file.stat().st_size
            header = self.headers.get("Range")
            a, b = 0, size - 1
            if header:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", header)
                if not match:
                    return self.send_error(416)
                a = int(match[1])
                b = min(int(match[2] or b), b)
                if a > b:
                    return self.send_error(416)
            self.send_response(206 if header else 200)
            if header:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            for k, v in {
                "Cache-Control": "no-store",
                "Content-Length": str(b - a + 1),
                "Content-Type": "text/html; charset=utf-8"
                if name.endswith(".html")
                else "audio/flac",
                "Accept-Ranges": "bytes",
                "Content-Security-Policy": "frame-ancestors 'none'",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Cross-Origin-Resource-Policy": "same-origin",
            }.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command == "HEAD":
                return
            with file.open("rb") as f:
                f.seek(a)
                try:
                    self.wfile.write(f.read(b - a + 1))
                except (ConnectionResetError, BrokenPipeError):
                    pass

    return Handler


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=0)
    args = p.parse_args()
    base = Path(__file__).resolve().parents[4] / "private/S2-audio-full/delivery"
    path = base / json.loads((base / "release.json").read_bytes())["lock"][:12]
    token = "/" + secrets.token_urlsafe(27) + "/"
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler(path, token)) as http:
        print(f"http://127.0.0.1:{http.server_port}" + token + "index.html", flush=True)
        http.serve_forever()
