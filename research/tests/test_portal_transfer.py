"""Проверка передачи допущенной копии на временном PCM16 без разговорной речи."""

import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
import zipfile

RESEARCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RESEARCH / "annotation/portal"))
sys.path.insert(0, str(RESEARCH / "intake/shevelev/editor"))
import transfer
import qc
from server import Store, make_export, validate_export


class Transfer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "approved.zip"
        self.stage = self.root / "import"
        self.site = "lab-test"
        self.experts = ["E01", "E02"]

    def unpack(self, checksum, mode="local", site=None):
        return transfer.unpack_release(
            self.out, checksum, mode, site or self.site, self.stage
        )

    def test_fixed_fixture_and_destination(self):
        checksum = transfer.fixture(self.out, self.site, self.experts)
        m, wav = self.unpack(checksum)
        self.assertEqual(
            (m["source"], m["duration"], m["experts"]), ("fixture", 8.0, self.experts)
        )
        self.assertEqual(wav.read_bytes(), transfer.fixture_wav())
        self.assertEqual(wav.parent, self.stage)
        with zipfile.ZipFile(self.out) as z:
            self.assertEqual(set(z.namelist()), {"release.json", "review.wav"})
        for mode, site, checksum_ in (
            ("local", "elsewhere", checksum),
            ("vps", self.site, checksum),
            ("local", self.site, "0" * 64),
        ):
            with self.assertRaises(ValueError):
                self.unpack(checksum_, mode, site)
        with self.assertRaises(FileExistsError):
            transfer.fixture(self.out, self.site, self.experts)
        self.assertEqual(transfer.digest(self.out), checksum)

    def test_shape_expiry_and_private_chunks(self):
        checksum = transfer.fixture(self.out, self.site, self.experts)
        meta, wav = self.unpack(checksum)
        b = bytearray(wav.read_bytes())
        wav.unlink()
        junk = b"LIST" + struct.pack("<I", 4) + b"INFO"
        b += junk
        struct.pack_into("<I", b, 4, len(b) - 8)
        altered_digest = hashlib.sha256(b).hexdigest()
        for change, data, extra in [
            ({"expires": int(time.time()) - 1}, transfer.fixture_wav(), False),
            ({"notes": "TEST private"}, transfer.fixture_wav(), False),
            ({}, transfer.fixture_wav(), True),
            ({"source": "shevelev", "media_sha256": altered_digest}, b, False),
            ({"media_sha256": altered_digest}, b, False),
        ]:
            with self.subTest(change=list(change), extra=extra):
                with zipfile.ZipFile(self.out, "w") as z:
                    z.writestr("release.json", transfer.encode({**meta, **change}))
                    z.writestr("review.wav", data)
                    if extra:
                        z.writestr("work/transcript.json", "{}")
                with self.assertRaises(ValueError):
                    self.unpack(transfer.digest(self.out))
                self.assertEqual(list(self.stage.iterdir()), [])

    def test_technical_qc_history_and_second_permission(self):
        media = self.root / "evidence"
        media.mkdir()
        (media / "review.wav").write_bytes(transfer.fixture_wav())
        (media / "expert.txt").write_text("Technical expert scope only")
        (media / "site.txt").write_text(
            "Separate technical document for local lab-test"
        )
        source = dict(
            id="TECH-QC",
            group="TG",
            sha256="a" * 64,
            analysis_sha256="b" * 64,
            manifest_sha256="c" * 64,
            receipt_sha256="d" * 64,
            batch="TECH",
            duration_s=8,
            parts=[dict(number=1, start=0, end=8000, clusters={"auto": [], "two": []})],
        )
        init = [
            dict(
                number=1,
                mode="two",
                cluster_roles={"auto": {}, "two": {}},
                turns=[
                    dict(
                        role="unknown", start=0, end=8000, text="TECH PRIVATE QC FIELD"
                    )
                ],
            )
        ]
        store = Store(self.root / "qc.sqlite3")
        permit = dict(
            call_id="TECH-QC",
            qc_revision=1,
            media_sha256=transfer.digest(media / "review.wav"),
            deployment="local",
            site=self.site,
            experts=self.experts,
            expires=int(time.time()) + 600,
            hosting_file="site.txt",
            hosting_sha256=transfer.digest(media / "site.txt"),
            confirmed=True,
            reviewer="TECH-QA",
        )
        permit_path = self.root / "placement.json"

        def pack(obj, dest, change=None):
            permit_path.write_bytes(transfer.encode({**permit, **(change or {})}))
            validate_export(obj, source)
            return transfer.approved_release(
                obj, media, permit_path, 1, source["duration_s"], dest
            )

        def obj():
            return make_export(source, store.read(source, init))

        with self.assertRaises(ValueError):
            pack(obj(), self.out)
        for step in list(qc.STEPS)[1:]:
            prev = obj()
            payload = dict(
                analysis_sha256=source["analysis_sha256"],
                revision=prev["base_revision"],
                step=step,
                reviewer="QA",
                confirmed=True,
                scope="Technical check only",
                authorized_experts=self.experts,
            )
            payload["from"] = prev["qc_state"]
            if step == "deidentified":
                payload["file"] = "review.wav"
            if step == "expert":
                payload["file"] = "expert.txt"
            store.transition(source, init, payload)

        final = obj()
        good = pack(final, self.out)
        meta, copy = self.unpack(good)
        self.assertEqual(transfer.digest(copy), permit["media_sha256"])
        self.assertEqual(
            (meta["contact"], meta["call_id"], meta["qc_revision"]), (1, "TECH-QC", 1)
        )
        self.assertEqual(
            meta["permission_sha256"], transfer.digest(media / "expert.txt")
        )
        with zipfile.ZipFile(self.out) as z:
            self.assertNotIn(b"TECH PRIVATE QC FIELD", z.read("release.json"))
            self.assertNotIn(b"expert.txt", z.read("release.json"))
        for change in (
            {"confirmed": False},
            {"qc_revision": 2},
            {"experts": ["E03"]},
            {"hosting_file": "expert.txt", "hosting_sha256": meta["permission_sha256"]},
            {"hosting_sha256": "0" * 64},
            {"hosting_file": "../expert.txt"},
        ):
            with self.assertRaises(ValueError):
                pack(final, self.root / "refused.zip", change)
        (media / "expert.txt").write_text("different document")
        with self.assertRaises(ValueError):
            pack(final, self.root / "refused.zip")
        self.assertFalse((self.root / "refused.zip").exists())
