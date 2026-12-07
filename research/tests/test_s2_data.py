"""Проверки S2-data на коротких интервалах без записей и текстов участников."""

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest

SHEVELEV = Path(__file__).resolve().parents[1] / "intake/shevelev"
sys.path[:0] = [str(SHEVELEV), str(SHEVELEV / "editor")]
from compare import differences
from server import Store, Conflict, validate, handler_for


def interval(a, b, k):
    return {"start_s": a, "end_s": b, "cluster": k}


class Comparison(unittest.TestCase):
    def test_permutation_and_missing_partition(self):
        a, b = (
            [interval(0, 2, 7), interval(2, 5, 3)],
            [interval(0, 2, 1), interval(2, 5, 0)],
        )
        result = differences(a, b, 5)
        self.assertEqual(result["joint_single_s"], 5)
        self.assertEqual(result["unmatched_after_permutation_s"], 0)
        result = differences([interval(0, 5, 9)], b, 5)
        self.assertEqual(result["unmatched_after_permutation_s"], 2)

    def test_overlap_coverage(self):
        result = differences(
            [interval(0, 3, 7), interval(2, 4, 8)], [interval(1, 3, 0)], 5
        )
        self.assertEqual(
            (
                result["auto_union_s"],
                result["two_union_s"],
                result["auto_overlap_s"],
                result["joint_single_s"],
                result["activity_symmetric_difference_s"],
            ),
            (4, 2, 1, 1, 2),
        )
        self.assertIsNone(result["two_smaller_cluster_s"])

    def test_empty(self):
        r = differences([], [], 1)
        self.assertEqual(r["two_k"], 0)
        self.assertEqual(r["joint_single_s"], 0)


class Manual(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Store(self.root / "manual.sqlite3")
        self.source = {
            "id": "TECH",
            "group": "GROUP",
            "sha256": "file",
            "analysis_sha256": "test-analysis",
            "context": False,
            "parts": [
                {
                    "number": 1,
                    "start": 0,
                    "end": 1000,
                    "excluded": False,
                    "clusters": {
                        "auto": [{"start": 0, "end": 800, "cluster": "0"}],
                        "two": [],
                    },
                    "asr": [{"start": 0, "end": 1000, "text": ""}],
                }
            ],
        }
        self.initial = [
            {
                "number": 1,
                "mode": "auto",
                "cluster_roles": {"auto": {"0": "unknown"}, "two": {}},
                "turns": [{"role": "unknown", "start": 0, "end": 1000, "text": ""}],
            }
        ]

    def payload(self):
        return {
            "analysis_sha256": self.source["analysis_sha256"],
            "revision": 0,
            "parts": self.store.read(self.source, self.initial)["parts"],
        }

    def test_revision_and_conflict(self):
        data = self.payload()
        data["parts"][0]["turns"][0]["text"] = "проверка интерфейса"
        data["parts"][0]["cluster_roles"]["auto"]["0"] = "other"
        self.assertEqual(self.store.save(self.source, data)["revision"], 1)
        with self.assertRaises(Conflict):
            self.store.save(self.source, data)
        data["revision"] = 1
        self.assertEqual(self.store.save(self.source, data)["revision"], 2)
        self.assertEqual(
            self.store.read(self.source, self.initial)["parts"], data["parts"]
        )
        self.assertEqual(self.initial[0]["turns"][0]["text"], "")
        self.assertEqual(
            self.store.read(
                {**self.source, "analysis_sha256": "different"}, self.initial
            )["revision"],
            0,
        )

    def test_invalid_bounds_and_roles(self):
        for key, val in [
            ("start", -1),
            ("end", 1001),
            ("end", 0),
            ("start", True),
            ("role", "auto_guess"),
        ]:
            data = self.payload()
            data["parts"][0]["turns"][0][key] = val
            with self.assertRaises(ValueError):
                validate(data["parts"], self.source)
        data = self.payload()
        data["parts"][0]["cluster_roles"]["auto"]["3"] = "client"
        with self.assertRaises(ValueError):
            validate(data["parts"], self.source)
        with self.assertRaises(ValueError):
            self.store.save(self.source, {**self.payload(), "analysis_sha256": "other"})

    def test_http_and_audio_range(self):
        path = self.root / "bytes"
        path.write_bytes(b"fLaC" + bytes(12))
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            handler_for(
                {"TECH": (self.source, self.initial)}, {"TECH": path}, self.store
            ),
        )
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        self.addCleanup(conn.close)

        def request(method, url, headers=None, data=None):
            conn.request(method, url, body=data, headers=headers or {})
            r = conn.getresponse()
            return r.status, r.read()

        status, body = request("GET", "/api/index")
        self.assertEqual(status, 200)
        token = json.loads(body)["token"]
        self.assertEqual(
            request("GET", "/audio/TECH", {"Range": "bytes=0-3"}), (206, b"fLaC")
        )
        self.assertEqual(
            request("GET", "/audio/TECH", {"Range": "bytes=44-50"})[0], 416
        )
        self.assertEqual(request("GET", "/api/index", {"Host": "example.org"})[0], 403)
        self.assertEqual(request("GET", "/audio/../manual.sqlite3")[0], 404)
        h = {
            "Origin": "http://example.org",
            "Content-Type": "application/json",
            "X-Editor-Token": token,
        }
        self.assertEqual(
            request("POST", "/api/call/TECH", h, json.dumps(self.payload()))[0], 403
        )
        h["Origin"] = f"http://127.0.0.1:{server.server_port}"
        self.assertEqual(
            request("POST", "/api/call/TECH", h, json.dumps(self.payload()))[0], 200
        )


if __name__ == "__main__":
    unittest.main()
