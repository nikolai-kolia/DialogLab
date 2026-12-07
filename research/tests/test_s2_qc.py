"""Жизненный цикл подтверждений в изолированной базе на техническом интервале."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import wave
import zipfile

WINDOWS = Path(__file__).resolve().parents[1] / "intake/shevelev/windows"
sys.path.insert(0, str(WINDOWS))
import workstation
from server import Conflict, Store, make_export, validate_export


class Control(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proof = self.root / "evidence"
        self.proof.mkdir()
        self.store = Store(self.root / "db.sqlite3")
        self.source = dict(
            id="TECH",
            group="QA",
            sha256="a" * 64,
            analysis_sha256="b" * 64,
            batch="QA",
            manifest_sha256="c" * 64,
            receipt_sha256="d" * 64,
            duration_s=1.0,
            parts=[dict(number=1, start=0, end=1000, clusters={"auto": [], "two": []})],
        )
        self.initial = [
            dict(number=1, mode="auto", cluster_roles={"auto": {}, "two": {}}, turns=[])
        ]
        self.sources = {"TECH": (self.source, self.initial)}

    def export(self):
        return make_export(self.source, self.store.read(self.source, self.initial))

    def move(self, step, **kw):
        base = self.export()
        data = {
            "analysis_sha256": self.source["analysis_sha256"],
            "revision": base["base_revision"],
            "from": base["qc_state"],
            "reviewer": "QA",
            "confirmed": True,
            "step": step,
        }
        self.store.transition(self.source, self.initial, {**data, **kw})

    def test_explicit_revision_and_stale_confirmation(self):
        self.assertEqual(self.export()["events"], [])
        for step, kw in [
            ("pii", {}),
            ("roles", {"confirmed": False}),
            ("roles", {"reviewer": " "}),
        ]:
            with self.assertRaises(ValueError):
                self.move(step, **kw)
        self.assertEqual(self.export()["base_revision"], 0)
        self.move("roles")
        with self.assertRaises(Conflict):
            self.move("transcript", revision=0)
        with self.assertRaises(ValueError):
            self.store.save(
                self.source,
                dict(
                    analysis_sha256=self.source["analysis_sha256"],
                    revision=1,
                    parts=self.initial,
                ),
            )
        self.move("pending")
        self.assertEqual(self.export()["base_revision"], 2)
        self.move("roles")
        self.store = Store(self.store.path)
        obj = self.export()
        self.assertEqual(
            [e["step"] for e in obj["events"]], ["roles", "pending", "roles"]
        )
        validate_export(obj, self.source)
        del obj["events"][1]
        with self.assertRaises(ValueError):
            validate_export(obj, self.source)

    def test_clearance_requires_copy_and_permission(self):
        for step in ("roles", "transcript", "boundaries", "pii", "human"):
            self.move(step)
        proof = dict(file="copy.wav", scope="QA")
        for filename in ("../copy.wav", "copy.wav"):
            with self.assertRaises(ValueError):
                self.move("deidentified", file=filename, scope="QA")

        def wav(frames):
            with wave.open(str(self.proof / "copy.wav"), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", ""))
                w.writeframes(bytes(frames * 2))

        wav(7980)
        with self.assertRaises(ValueError):
            self.move("deidentified", **proof)
        wav(8000)
        self.move("deidentified", **proof)
        grant = dict(file="grant.txt", scope="QA only", authorized_experts=["E01"])
        (self.proof / "grant.txt").write_text("QA")
        with self.assertRaises(ValueError):
            self.move("expert", **{**grant, "authorized_experts": []})
        wav(8001)
        with self.assertRaises(ValueError):
            self.move("expert", **grant)
        wav(8000)
        self.move("expert", **grant)
        obj = self.export()
        validate_export(obj, self.source)
        self.assertEqual(obj["expert_clearance"]["authorized_experts"], ["E01"])
        self.assertTrue(
            all(
                e["reviewer"] == "QA"
                and e["confirmed"]
                and e["at"]
                and e["revision"] == 1
                for e in obj["events"]
            )
        )
        self.move("pending")
        self.assertIsNone(self.export()["expert_clearance"])

    def test_export_links_and_tamper(self):
        self.move("roles")
        obj = self.export()
        for key in (
            "analysis_sha256",
            "manifest_sha256",
            "receipt_sha256",
            "source_sha256",
            "batch",
            "qc_state",
        ):
            with self.assertRaises(ValueError):
                validate_export({**obj, key: "other"}, self.source)
        path = workstation.export_return(self.root, self.sources, self.store)
        self.assertEqual(workstation.verify_return(path, self.sources), ["TECH"])
        bad = self.root / "bad.zip"
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(bad, "w") as dst:
            for n in src.namelist():
                dst.writestr(n, src.read(n) + (b" " if n == "TECH.json" else b""))
        with self.assertRaises(ValueError):
            workstation.verify_return(bad, self.sources)
        plain = self.root / "bad.json"
        obj = deepcopy(obj)
        obj.update(events=[], base_revision=0, saved=None, qc_state="pending")
        obj["parts"][0]["mode"] = "two"
        plain.write_text(json.dumps(obj))
        with self.assertRaises(ValueError):
            workstation.verify_return(plain, self.sources)
