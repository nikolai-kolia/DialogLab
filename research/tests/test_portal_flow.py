"""Приёмочный цикл на изолированной фикстуре TECH. Не читает рабочие данные."""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from http.cookiejar import CookieJar
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request
from zipfile import ZipFile

ANNOTATION = Path(__file__).resolve().parents[1] / "annotation"
sys.path.insert(0, str(ANNOTATION))

try:
    import flask
    from werkzeug.serving import make_server, WSGIRequestHandler
except ModuleNotFoundError:
    flask = None

from merge_reviews import comparison


def portal_cli(*args, env=None):
    cmd = [sys.executable, "-m", "portal.manage", *map(str, args)]
    result = subprocess.run(
        cmd, cwd=ANNOTATION, env=env, capture_output=True, text=True
    )
    if result.returncode:
        # Coordinator invite is printed to stdout; keep it out of test diagnostics.
        raise RuntimeError(f"portal.manage {args[0]}: {result.stderr.strip()}")
    return result.stdout.strip()


@dataclass
class Reply:
    status: int
    headers: object
    body: bytes

    def json(self):
        return json.loads(self.body)


class Visitor:
    def __init__(self, origin):
        self.origin = origin
        self.http = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
        self.csrf = ""

    def request(self, route, payload=None, headers=None):
        data = None
        h = {}
        if payload is not None:
            data = json.dumps(payload).encode()
            h = {"Content-Type": "application/json", "Origin": self.origin}
            if self.csrf:
                h["X-CSRF"] = self.csrf
        h.update(headers or {})
        try:
            resp = self.http.open(
                Request(self.origin + route, data=data, headers=h), timeout=12
            )
        except HTTPError as error:
            resp = error
        with resp:
            return Reply(resp.status, resp.headers, resp.read())

    def ok(self, route, payload=None, headers=None):
        res = self.request(route, payload, headers)
        if not 200 <= res.status < 300:
            raise AssertionError(f"{route} вернул {res.status}: {res.body[:250]!r}")
        return res

    def login(self, invite):
        result = self.ok("/api/login", {"code": invite})
        me = self.ok("/api/me").json()
        self.csrf = me["csrf"]
        return result


@dataclass
class Study:
    origin: str
    admin: Visitor
    call_id: str
    folder: Path

    def register(self, expert):
        return self.admin.ok("/api/admin/experts", {"expert": expert}).json()["invite"]

    def assign(self, expert):
        self.admin.ok("/api/admin/assign", {"expert": expert, "id": self.call_id})


@contextmanager
def study():
    from portal.app import create_app
    from portal.transfer import fixture

    class Quiet(WSGIRequestHandler):
        def log_request(self, *args, **kwargs):
            pass

    with tempfile.TemporaryDirectory(prefix="dialoglab-web-test-") as tmp:
        folder = Path(tmp)
        http = make_server("127.0.0.1", 0, None, threaded=True, request_handler=Quiet)
        origin = f"http://127.0.0.1:{http.server_port}"
        env = {
            "PORTAL_ORIGIN": origin,
            "PORTAL_HOME": str(folder / "private"),
            "PORTAL_DEPLOYMENT": "local",
            "PORTAL_SITE": "qa",
            "PORTAL_FIXTURE": "1",
        }
        try:
            with patch.dict(os.environ, env):
                release = folder / "release.zip"
                digest = fixture(release, "qa", ["E01", "E02"])
                assert digest == hashlib.sha256(release.read_bytes()).hexdigest()
                portal_cli("import-release", release, "--sha256", digest)
                invite = portal_cli("coordinator", "--code", "CO01").splitlines()[-1]
                http.app = create_app()
                thread = Thread(target=http.serve_forever, daemon=True)
                thread.start()
                try:
                    admin = Visitor(origin)
                    admin.login(invite)
                    calls = admin.ok("/api/admin").json()["calls"]
                    assert len(calls) == 1 and calls[0]["call_id"] == "TECH-01"
                    yield Study(origin, admin, calls[0]["id"], folder)
                finally:
                    http.shutdown()
                    thread.join(timeout=5)
        finally:
            http.server_close()


def technical_record(expert):
    """Фикстура с отличиями K1/O, реальный балл тут не кодируется."""

    def item(value):
        required = value not in {"NA", "ND"}
        return {
            "value": value,
            "note": f"Техническая проверка {expert}",
            "start": "0.5" if required else "",
            "end": "1.5" if required else "",
        }

    skills = {f"K{i}": item("2") for i in range(1, 9)}
    skills["K1"] = item("1" if expert == "E01" else "3")
    skills["K7"], skills["K8"] = item("NA"), item("ND")
    return {
        "role": "first",
        "skills": skills,
        "outcome": item("O1" if expert == "E01" else "O2"),
        "deal_evidence": "unavailable",
    }


@unittest.skipUnless(
    flask, "Установите зависимости из research/annotation/portal/requirements.txt"
)
class ExpertWorkflow(unittest.TestCase):
    def assert_denied(self, visitor, route, payload=None, headers=None):
        res = visitor.request(route, payload, headers)
        self.assertIn(res.status, range(400, 500), f"{route}: {res.status}")

    def test_two_independent_forms_to_separate_target(self):
        with study() as s:
            admin, cid = s.admin, s.call_id
            task = "/api/tasks/" + cid
            case = "/api/admin/cases/" + cid
            audio = "/audio/" + cid
            anon = Visitor(s.origin)
            self.assert_denied(anon, audio)
            self.assert_denied(anon, "/api/admin/export")

            visitors = {}
            for code in ("E01", "E02", "E03"):
                grant = s.register(code)
                v = visitors[code] = Visitor(s.origin)
                cookie = v.login(grant).headers.get("Set-Cookie", "").lower()
                self.assertIn("httponly", cookie)
                self.assertIn("samesite", cookie)
                self.assert_denied(anon, "/api/login", {"code": grant})
                self.assertEqual(v.ok("/api/tasks").json()["tasks"], [])
                self.assert_denied(v, audio, headers={"Range": "bytes=0-43"})
                self.assert_denied(v, "/api/admin/export")
            first, second, outsider = visitors.values()
            self.assert_denied(admin, "/api/admin/assign", {"expert": "E03", "id": cid})
            s.assign("E01")
            s.assign("E02")
            self.assert_denied(outsider, task)
            chunk = first.ok(audio, headers={"Range": "bytes=0-43"})
            self.assertEqual(chunk.status, 206)
            self.assertEqual(len(chunk.body), 44)
            self.assertEqual(chunk.body[:4], b"RIFF")
            self.assertIn("no-store", chunk.headers["Cache-Control"])

            left = first.ok(task).json()
            for forbidden in (
                "TECH-01",
                "TECH-G01",
                "source_sha256",
                "qc_revision",
                "transcript",
            ):
                self.assertNotIn(forbidden, json.dumps(left))
            self.assertEqual(len(left["package"]["calls"]), 1)
            row_a = technical_record("E01")
            row_b = technical_record("E02")
            payload = {"record": row_a, "revision": left["revision"]}
            self.assert_denied(first, task + "/draft", payload, {"X-CSRF": ""})
            self.assert_denied(
                first, task + "/draft", payload, {"Origin": "https://example.invalid"}
            )
            saved = first.ok(task + "/draft", payload).json()
            self.assertEqual(saved["status"], "draft")
            self.assert_denied(first, task + "/draft", payload)
            self.assertEqual(first.ok(task).json()["record"], row_a)
            self.assertNotIn("Техническая проверка E01", second.ok(task).body.decode())
            bad = json.loads(json.dumps(row_a))
            bad["skills"]["K2"]["end"] = "99999"
            self.assert_denied(
                first, task + "/final", {"revision": saved["revision"], "record": bad}
            )
            ended = first.ok(
                task + "/final", {"revision": saved["revision"], "record": row_a}
            ).json()
            self.assertEqual(ended["status"], "final")
            self.assert_denied(
                first, task + "/draft", {"revision": ended["revision"], "record": row_b}
            )
            hidden = admin.ok(case).json()
            self.assertFalse(hidden["ready"])
            self.assertFalse(hidden["entries"])
            self.assert_denied(second, case)
            second.ok(
                task + "/final",
                {"record": row_b, "revision": second.ok(task).json()["revision"]},
            )
            rows = admin.ok(case).json()
            self.assertTrue(rows["ready"])
            self.assertEqual(set(rows["values"]["K1"]), {"1", "3"})
            self.assertEqual(set(rows["values"]["outcome"]), {"O1", "O2"})
            self.assertCountEqual(
                [e["expert"] for e in rows["entries"]], ["E01", "E02"]
            )
            self.assertEqual(
                first.ok("/api/tasks").json()["tasks"][0]["status"], "final"
            )

            def zip_entries():
                with ZipFile(BytesIO(admin.ok("/api/admin/export").body)) as z:
                    return {n: z.read(n) for n in z.namelist()}

            before = zip_entries()
            primaries = [f"calls/{cid}/primary/{e}.json" for e in ("E01", "E02")]
            packages = [
                json.loads(before[f"calls/{cid}/assignments/{e}.json"])
                for e in ("E01", "E02")
            ]
            paired = comparison(packages, [before[n] for n in primaries])
            self.assertCountEqual(
                paired["category_disagreements"][cid], ["K1", "outcome"]
            )
            self.assertIsNone(paired["adjudication"])
            self.assertEqual(before["fixture.jsonl"].strip(), b"")
            values = {k: v["value"] for k, v in row_a["skills"].items()}
            values.update(role="first", outcome="O1")
            decision = {
                "method": "consensus",
                "rationale": "Техническое решение для проверки вывода",
                "values": values,
            }
            self.assert_denied(first, case + "/decision", decision)
            admin.ok(case + "/decision", decision)
            self.assert_denied(admin, case + "/decision", decision)
            after = zip_entries()
            self.assertEqual(
                [after[n] for n in primaries], [before[n] for n in primaries]
            )
            self.assertEqual(
                json.loads(after[f"calls/{cid}/decision.json"])["values"], values
            )
            self.assertEqual(len(after["fixture.jsonl"].splitlines()), 1)
            target = json.loads(after["fixture.jsonl"])
            self.assertTrue(target["technical_fixture"])
            self.assertEqual(target["case_group"], "TECH-G01")
            self.assertEqual(target["targets"]["outcome"], "O1")
            for key, original_category in (("K7", "NA"), ("K8", "ND")):
                self.assertEqual(target["categories"][key], original_category)
                self.assertFalse(target["observed"][key])
                self.assertIsNone(target["targets"][key])
            self.assertFalse(after["ml.jsonl"].strip())
            self.assertIn("agreement.json", after)
            self.assertNotIn("E02", first.ok(task).body.decode())
            admin.ok("/api/admin/revoke", {"expert": "E01"})
            self.assert_denied(first, audio)
            self.assert_denied(first, task)
            portal_cli("close-study")
            self.assert_denied(second, audio)


if __name__ == "__main__":
    unittest.main()
