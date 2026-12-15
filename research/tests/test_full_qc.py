"""Small non-identifying contract tests for the owner-only technical queue."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "intake/shevelev/full"
sys.path.insert(0, str(HERE))
import align_full as align
import assemble
import capture
import import_qc
import replay
import timing


class TechnicalQueue(unittest.TestCase):
    def setUp(self):
        self.r = {
            "bounds": [[0, 1000], [1000, 2000]],
            "listen": ["hash"],
            "code": "T99",
            "paths": ["path"],
        }
        self.ts = [
            {
                "part": i + 1,
                "start": i * 1000,
                "end": (i + 1) * 1000,
                "text": "[x]",
                "role": "unknown",
                "flags": [],
                "speaker": "A",
                "n": i,
            }
            for i in range(2)
        ]
        self.doc = {
            "lock": "test",
            "records": [dict(**self.r, turns=self.ts, windows=[{"key": "T99-0"}])],
        }

    def test_edit_list(self):
        align.validate(self.r, self.ts)
        for field, value in [
            ("end", 1001),
            ("start", -1),
            ("role", "automatic"),
            ("speaker", "AA"),
        ]:
            ts = copy.deepcopy(self.ts)
            ts[0][field] = value
            with self.assertRaises(ValueError):
                align.validate(self.r, ts)
        for ts in (self.ts[:1], self.ts + [self.ts[0]]):
            with self.assertRaises(ValueError):
                align.validate(self.r, ts)

    def test_overlap_coverage(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(capture, "W", Path(root)),
        ):
            dest = Path(root) / "input/T99/0.wav"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(capture.wavebytes(bytes(64000)))
            clips = [
                {
                    "clip": [n, a, b, 0],
                    "sha": capture.digest(capture.get(self.r, 0, a, b)),
                }
                for n, a, b in [(1, 0, 500), (1, 400, 1000), (2, 1000, 2000)]
            ]
            align.audit_clips(self.r, clips)
            for packet in [
                clips[1:],
                clips[:-1],
                clips + clips[-1:],
                clips[:1] + clips[2:],
                [dict(clips[0], sha="wrong"), *clips[1:]],
                [dict(clips[0], clip=[1, 0, 1001, 0]), *clips[1:]],
            ]:
                with self.assertRaises(ValueError):
                    align.audit_clips(self.r, packet)
            with self.assertRaises(ValueError):
                align.audit_clips(dict(self.r, listen=["a", "b"]), clips)

    def test_voice_support(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(capture, "W", Path(root)),
        ):
            dest = Path(root) / "input/T99/0.wav"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(capture.wavebytes(bytes(64000)))
            a = [
                dict(self.ts[0], speaker=n, start=i * 500, end=(i + 1) * 500, text="x")
                for i, n in enumerate("AB")
            ]
            b = [dict(t, speaker=n) for t, n in zip(a, "BA", strict=True)]
            self.assertEqual(
                align.audio_map(self.r, a, b, 1)["mapping"], {"A": "B", "B": "A"}
            )

    def test_provenance(self):
        docs = {"A": self.ts, "B": self.ts, "record": self.r}
        self.assertEqual(replay.patch(docs, {"0": "[x2]"})[0]["origin"], "replay")
        self.assertEqual(self.ts[0]["text"], "[x]")
        for bad in [
            {"0": {"part": 2}},
            {"0": {"start": 1300}},
            {"0": {"start": 9000}},
            {"0": None},
        ]:
            with self.assertRaises(ValueError):
                replay.patch(docs, bad)

    def test_fixed_version(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "review.json"
            capture.save(p, self.r)
            capture.save(p, self.r)
            with self.assertRaises(ValueError):
                capture.save(p, {})
            self.assertEqual(capture.read(p), self.r)

    def test_owner_binding(self):
        def backup(work):
            payload = json.dumps(work)
            return json.dumps(
                {
                    "format": "DialogLab-owner-1",
                    "checksum": capture.digest(payload.encode()),
                    "payload": payload,
                }
            )

        item = {k: v for k, v in self.ts[0].items() if k not in ("n", "part")}
        doc = {"lock": "test", "marks": {"T99-0": "edit"}, "edits": {"T99/0": item}}
        valid = backup(doc)
        self.assertEqual(import_qc.valid_copy(valid, self.doc), doc)
        for bad in (
            backup(dict(doc, lock="different")),
            backup(dict(doc, marks={"bad": "keep"})),
            valid.replace("test", "other"),
            backup(dict(doc, edits={"T99/0": dict(item, end=1500)})),
            backup(dict(doc, marks={"T99-0": "human_reviewed"})),
        ):
            with self.assertRaises(ValueError):
                import_qc.valid_copy(bad, self.doc)

    def test_time_and_channel(self):
        self.assertEqual(assemble.merge_time([(1, 7), (4, 9), (10, 12)]), 10)
        self.assertEqual(timing.context(self.r, self.ts[1]), [1000, 2000])
        self.assertEqual(
            timing.channel({"sha": [1, 2]}, {"channel": 1, "speaker": "A"}), 1
        )
        self.assertEqual(align.norm("Ё, [x] э-э!"), align.norm("е э э"))
        self.assertEqual(align.norm("X?"), align.norm("x."))
