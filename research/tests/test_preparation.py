"""Только технические сигналы, пустые бланки и изолированные примеры валидации."""

import csv
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import numpy as np

RESEARCH = Path(__file__).resolve().parents[1]
for folder in ("features", "data", "annotation", "intake/shevelev"):
    sys.path.insert(0, str(RESEARCH / folder))
# Модули проекта запускаются как самостоятельные скрипты.
import analyze  # noqa: E402
import extract_pilot as ib  # noqa: E402
import intake  # noqa: E402
import merge_reviews as mr  # noqa: E402
import prepare_review as form  # noqa: E402


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def csv_bytes(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, rows[0])
    w.writeheader()
    for r in rows:
        w.writerow(
            {k: json.dumps(v) if isinstance(v, list) else v for k, v in r.items()}
        )
    return buf.getvalue().encode()


class Signals(unittest.TestCase):
    def test_pitch_and_missing(self):
        tone = 0.2 * np.sin(np.arange(32000) * 2 * np.pi * 200 / 16000)
        f, n = ib.pitch(tone)
        self.assertAlmostEqual(f, 200, delta=2)
        self.assertGreaterEqual(n, 10)
        for signal in [np.zeros(32000), np.zeros(100)]:
            self.assertEqual(ib.pitch(signal), (None, 0))

    def test_vad(self):
        signal = np.repeat([0.0, 0.004, 0.012, 0.0], 320)
        self.assertEqual(analyze.vad_ranges(signal), [[0.04, 0.06]])
        active, _ = ib.audio_stats(signal)
        self.assertEqual(active.tolist(), [False, False, True, False])

    def test_switches(self):
        a = np.repeat([True, False, True, False], [12, 3, 12, 15])
        b = ~a
        self.assertEqual(ib.switches(a, b), 1)
        self.assertEqual(ib.switches(a[:27], b[:27]) + ib.switches(a[27:], b[27:]), 0)

    def test_speed(self):
        p = analyze.measure_segment(np.zeros(16000), "excerpt_speed", None)
        self.assertIsNone(p["vad_s"])
        self.assertIsNone(p["anonymous_clusters"])

    def test_missing_asr_and_roles(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "asr.json"
            call = {
                "id": "T",
                "asr_path": str(p),
                "duration_s": 1,
                "asr_sha256": "",
                "audio": [{"channel": "SPEAKER_00"}, {"channel": "SPEAKER_01"}],
            }
            with self.assertRaises(FileNotFoundError):
                ib.extract(call, 0, None)
            p.write_text(
                json.dumps(
                    {
                        "conversation_id": "T",
                        "text_origin": "asr_unverified",
                        "windows": [],
                    }
                )
            )
            call["asr_sha256"] = intake.sha(p)
            for role in [None, True, 2]:
                with self.assertRaisesRegex(ValueError, "каналов"):
                    ib.extract(call, role, None)
            with self.assertRaisesRegex(ValueError, "распознанных"):
                ib.extract(call, 0, None)


class Delivery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.path = self.base / "tone.flac"
        # Различные частоты в каналах проверяют порядок и шкалу PCM.
        n = 44100
        t = np.arange(n) / n
        self.pcm = (
            (np.column_stack([np.sin(2 * np.pi * f * t) for f in (200, 300)]) * 3000)
            .astype("<i2")
            .tobytes()
        )
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "s16le",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-i",
                "pipe:",
                "-c:a",
                "flac",
                str(self.path),
            ],
            input=self.pcm,
            check=True,
        )
        self.row = {
            "call_id": "T",
            "catalog_call_id": "T",
            "case_group": "E",
            "video_id": "V",
            "path": "calls/T.flac",
            "scope": "published",
            "acoustic_use": "per_contiguous_segment_only",
            "codec": "FLAC",
            "sample_rate_hz": 44100,
            "channels": 2,
            "pcm_bits": 16,
            "n_frames": n,
            "duration_s": 1,
            "splice_count": 1,
            "sha256": intake.sha(self.path),
            "pcm_sha256": sha(self.pcm),
            "source_ranges_s": [[10, 10.5], [20, 20.5]],
        }
        self.edits = []
        for i, start in enumerate((10, 20)):
            self.edits.append(
                {
                    "call_id": "T",
                    "case_group": "E",
                    "segment": str(i + 1),
                    "clip_start_frame": str(22050 * i),
                    "clip_end_frame_exclusive": str(22050 * (i + 1)),
                    "clip_start_s": str(i * 0.5),
                    "clip_end_s": str((i + 1) * 0.5),
                    "source_start_s": str(start),
                    "source_end_s": str(start + 0.5),
                    "removed_since_previous_s": str(9.5 if i else 0),
                    "pcm_sha256": sha(self.pcm[i * 88200 : (i + 1) * 88200]),
                }
            )
        self.meta = {
            "manifest.json": json.dumps([self.row]).encode(),
            "manifest.csv": csv_bytes([self.row]),
            "edit_map.csv": csv_bytes(self.edits),
            "catalog_coverage.csv": csv_bytes(
                [
                    {
                        "catalog_call_id": "T",
                        "video_id": "V",
                        "status": "exported",
                        "audio_ids": ["T"],
                    }
                ]
            ),
            "HANDOFF_TO_DIALOGLAB.md": b"QA",
            "INTAKE_REVIEW.md": b"QA",
        }

    def test_import_idempotent_segments_and_resample(self):
        zpath = self.base / "input.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            for n, b in self.meta.items():
                z.writestr(n, b)
            z.write(self.path, "calls/T.flac")
        out = intake.import_delivery(
            zpath, zpath, self.base / "out", require_complete=True
        )
        with self.assertRaisesRegex(ValueError, "Неполная партия"):
            intake.import_delivery(
                zpath, None, self.base / "out", require_complete=True
            )
        self.assertEqual(intake.import_delivery(zpath, zpath, self.base / "out"), out)
        _, _, edits = intake.load_batch(out)
        for e in edits["T"]:
            self.assertEqual(
                analyze.decode_interval(out / "calls/T.flac", e).shape, (8000, 2)
            )

    def test_damage_wrong_rate_hash_pcm(self):
        for key, val in [
            ("sha256", "0" * 64),
            ("sample_rate_hz", 16000),
            ("pcm_sha256", "0" * 64),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                intake.decode_checked(self.path, {**self.row, key: val}, self.edits)
        changed = deepcopy(self.edits)
        changed[0]["pcm_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            intake.decode_checked(self.path, self.row, changed)
        self.path.write_bytes(b"bad flac")
        with self.assertRaises((ValueError, subprocess.CalledProcessError, KeyError)):
            intake.decode_checked(
                self.path, {**self.row, "sha256": intake.sha(self.path)}, self.edits
            )

    def test_linked_contact_order_and_cleared_copy(self):
        from types import SimpleNamespace

        batch = self.base / "batch"
        (batch / "metadata").mkdir(parents=True)
        (batch / "metadata/manifest.json").write_text("[]")
        (batch / "calls").mkdir()
        rows = {}
        for cid, start in [("tech-later", 20), ("tech-earlier", 1)]:
            row = {
                **self.row,
                "call_id": cid,
                "path": f"calls/{cid}.flac",
                "source_ranges_s": [[start, start + 1]],
            }
            (batch / row["path"]).write_bytes(self.path.read_bytes())
            rows[cid] = row
        receipt = {"checked_ids": list(rows)}
        args = SimpleNamespace(
            source="shevelev",
            expert="TEST",
            batch=batch,
            rubric_version="1.1",
            call=None,
            case_group=["E"],
            internal_preview=True,
            clearance=None,
        )
        private = self.base / "private"
        with (
            patch.object(form, "PRIVATE", private),
            patch.object(intake, "load_batch", return_value=(receipt, rows, {})),
        ):
            target, calls = form.make_package(args)
            assignment = json.loads((target / "assignment.json").read_text())
            mapping = json.loads(
                (
                    private
                    / "coordinator"
                    / (assignment["assignment_sha256"] + ".json")
                ).read_text()
            )
            self.assertEqual(
                [mapping[c["id"]] for c in calls], ["tech-earlier", "tech-later"]
            )
            self.assertEqual([c["contact"] for c in calls], [1, 2])
            self.assertEqual(calls[0]["group"], calls[1]["group"])
            self.assertNotIn("tech-earlier", (target / "index.html").read_text())
            self.assertNotIn("0", [v for v, _ in assignment["roles"]])
            args.internal_preview = False
            with self.assertRaises(ValueError):
                form.make_package(args)
            grants = {}
            for c in calls:
                wav = target / "media" / (c["id"] + ".wav")
                grants[mapping[c["id"]]] = {
                    "human_reviewed": True,
                    "audio_pii_cleared": True,
                    "permission_ref": "technical-fixture",
                    "authorized_experts": ["TEST"],
                    "source_sha256": self.row["sha256"],
                    "review_wav": str(wav.relative_to(private)),
                    "review_sha256": intake.sha(wav),
                }
            args.clearance = private / "grants.json"
            args.clearance.write_text(json.dumps(grants))
            approved, other_calls = form.make_package(args)
            self.assertEqual(calls, other_calls)
            self.assertEqual(
                json.loads((approved / "assignment.json").read_text())["mode"],
                "independent",
            )
            args.expert = "OTHER"
            with self.assertRaises(ValueError):
                form.make_package(args)
            args.expert = "TEST"
            receipt["checked_ids"].pop()
            with self.assertRaises(ValueError):
                form.make_package(args)

    def test_bad_zip_and_catalog(self):
        zpath = self.base / "unsafe.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            z.writestr("../outside", "x")
        with zipfile.ZipFile(zpath) as z, self.assertRaises(ValueError):
            intake.inspect_zip(z)
        with self.assertRaises(ValueError):
            intake.read_catalog(
                {**self.meta, "manifest.csv": csv_bytes([{**self.row, "n_frames": 3}])}
            )
        changed = deepcopy(self.edits)
        changed[1]["clip_start_frame"] = "22051"
        with self.assertRaises(ValueError):
            intake.read_catalog({**self.meta, "edit_map.csv": csv_bytes(changed)})
        with self.assertRaises(ValueError):
            intake.read_catalog(
                {
                    **self.meta,
                    "catalog_coverage.csv": csv_bytes(
                        [
                            {
                                "catalog_call_id": "T",
                                "video_id": "X",
                                "status": "exported",
                                "audio_ids": ["T"],
                            }
                        ]
                    ),
                }
            )


class Forms(unittest.TestCase):
    def setUp(self):
        self.p = {
            "form_version": "test",
            "assignment_sha256": "test",
            "mode": "independent",
            "rubric_version": "1.1",
            "expert": "T1",
            "source": "test",
            "manifest_sha256": "m",
            "rubric_sha256": "r",
            "roles": [["unclear", "ND"]],
            "calls": [
                {"id": "TEST", "group": "TEST_GROUP", "contact": 1, "duration": 2}
            ],
        }
        item = {"value": "ND", "start": "", "end": "", "note": "Техническая проверка."}
        row = {
            "role": "unclear",
            "skills": {k: dict(item) for k in mr.SKILLS},
            "outcome": dict(item),
            "deal_evidence": "unavailable",
        }
        self.f = {
            **{k: self.p[k] for k in mr.TOKEN},
            "status": "final",
            "exported_at": "2026-12-07T00:00:00Z",
            "records": {"TEST": row},
        }

    def test_independent_merge_preserves_bytes_and_difference(self):
        p2 = {**self.p, "expert": "T2"}
        f2 = deepcopy(self.f)
        f2["expert"] = "T2"
        f2["records"]["TEST"]["outcome"].update(value="O5", start="0", end="1")
        with tempfile.TemporaryDirectory() as td, patch.object(mr, "PRIVATE", Path(td)):
            base = Path(td)
            files = [base / str(i) for i in range(4)]
            for p, v in zip(files, [self.p, p2, self.f, f2]):
                p.write_text(json.dumps(v, indent=2))
            out = base / "pair.zip"
            result = mr.merge(files[:2], files[2:], out)
            self.assertEqual(result["category_disagreements"], {"TEST": ["outcome"]})
            with zipfile.ZipFile(out) as z:
                for i in (0, 1):
                    self.assertEqual(
                        z.read(f"expert-{i + 1}.json"), files[2 + i].read_bytes()
                    )
            with self.assertRaises(FileExistsError):
                mr.merge(files[:2], files[2:], out)

    def test_rejects_bad_forms(self):
        with self.assertRaises(ValueError):
            mr.comparison([self.p, self.p], [json.dumps(self.f).encode()] * 2)
        for key, val in [
            ("status", "draft"),
            ("mode", "internal_preview"),
            ("rubric_sha256", "bad"),
        ]:
            with self.assertRaises(ValueError):
                mr.validate(self.p, json.dumps({**self.f, key: val}).encode())
        for val, a, b in [("O1", "0", "nan"), ("O1", "0", "3"), ("missing", "0", "1")]:
            f = deepcopy(self.f)
            f["records"]["TEST"]["outcome"].update(value=val, start=a, end=b)
            with self.assertRaises(ValueError):
                mr.validate(self.p, json.dumps(f).encode())
        f = deepcopy(self.f)
        f["records"]["TEST"]["skills"]["K1"].update(value="2", start="0", end="1")
        with self.assertRaises(ValueError):
            mr.validate(self.p, json.dumps(f).encode())
        with self.assertRaises(ValueError):
            mr.decode(b'{"x":0,"x":1}')

    def test_expert_gate(self):
        with self.assertRaises(ValueError):
            form.checked_copy({}, "TEST", "s", 2, "T2", Path("unused"))


if __name__ == "__main__":
    unittest.main()
