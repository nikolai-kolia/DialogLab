"""Технические проверки S2-pilot-ready без корпуса, личных заметок и базы QC."""

from copy import deepcopy
import unittest
from research.intake.shevelev.pilot_ready.case import TOTAL, A, B, measure
from research.intake.shevelev.pilot_ready.clips import mask, pcm, wav
from research.intake.shevelev.pilot_ready.intervals import (
    allowed_pair,
    compare_findings,
    subtract,
    duration,
    inside,
    union,
)
from research.intake.shevelev.pilot_ready.verify_owner import (
    canonical,
    digest,
    check_export,
)


class Signals(unittest.TestCase):
    def setUp(self):
        self.src = b"\1\0" * 16 * TOTAL
        self.a = mask(self.src, *A)
        self.b = mask(self.src, *B)

    def test_allowed_and_natural_zero(self):
        src = mask(self.src, 41100, 41110)
        d = measure(src, self.a, mask(src, *B))
        self.assertEqual(
            (d["eligible_samples"], d["actual_changed"], d["unchanged_zero_in_delta"]),
            (47200, 47040, 160),
        )
        self.assertEqual(
            (
                d["old_mask_samples"],
                d["new_mask_samples"],
                d["fixed_sensitive_samples"],
            ),
            (142400, 95200, 16000),
        )

    def test_silence_not_speech(self):
        raw = bytes(len(self.src))
        self.assertEqual(measure(raw, raw, raw)["actual_changed"], 0)

    def test_shift_opening_leak(self):
        for idx in (
            0,
            35050 * 32,
            37810 * 32,
            41000 * 32 - 1,
            43950 * 32,
            len(self.b) - 1,
        ):
            invalid = bytearray(self.b)
            invalid[idx] ^= 1
            with self.subTest(sample=idx), self.assertRaises(ValueError):
                measure(self.src, self.a, invalid)

    def test_truncate(self):
        with self.assertRaises(ValueError):
            measure(self.src, self.a, self.b[2:])
        with self.assertRaises(ValueError):
            pcm(wav(self.b)[:-2])

    def test_incomplete_delta(self):
        with self.assertRaises(ValueError):
            measure(self.src, self.a, mask(self.src, 35050, 41001))

    def test_wav_roundtrip(self):
        self.assertEqual(self.b, pcm(wav(self.b)))


class Windows(unittest.TestCase):
    def test_duplicate_touch_gaps(self):
        hits = [
            dict(span=x, located_elsewhere=False)
            for x in [[1, 3], [1, 3], [2, 4], [4, 5]]
        ]
        hits.append(dict(span=[0, 5], located_elsewhere=True))
        d = compare_findings(hits, [[1, 5]])
        self.assertEqual(
            (
                d["used"]["overlap_pairs"],
                d["used"]["in_overlap"],
                d["used"]["adjacent_pairs"],
            ),
            (3, 3, 1),
        )
        self.assertEqual(d["unique"]["overlap_pairs"], 1)
        self.assertEqual(d["merged"]["overlap_pairs"], 0)
        with self.assertRaises(ValueError):
            compare_findings(hits, [[1, 4]])

    def test_cuts(self):
        windows = subtract(
            [[0, 100], [100, 130]], [[20, 35], [0, 9], [45, 95], [23, 40]]
        )
        self.assertEqual(windows, [[9, 20], [40, 45], [95, 100], [100, 130]])
        self.assertTrue(allowed_pair(9, 19, windows))
        for a, b in [(0, 9), (9, 20), (11, 43), (98, 100), (102, 100), (101, 130)]:
            self.assertFalse(allowed_pair(a, b, windows))
        self.assertEqual(inside(windows, [[10, 14], [18, 33]]), [[10, 14], [18, 20]])
        self.assertEqual(duration(windows), 51)
        with self.assertRaises(ValueError):
            union([[2, 2]])


class Triage(unittest.TestCase):
    def test_priority_and_replay_are_distinct(self):
        from research.intake.shevelev.pilot_ready.review import classify, LEVELS

        example = dict(
            code="TECH",
            copy_alert=False,
            flags=[["quasi", 1, 2]],
            obs="EEEEEEEEE",
            masks=[],
        )
        self.assertEqual(classify(example, [])[0], LEVELS[0])
        self.assertEqual(classify(example, [], reuse_prior=True)[0], LEVELS[2])
        for hazard in [dict(copy_alert=True), dict(obs="EEEEEEELP")]:
            self.assertEqual(classify({**example, **hazard}, [], True)[0], LEVELS[0])
        self.assertEqual(classify(example, [dict(span=[1, 2])], True)[0], LEVELS[1])


class Notes(unittest.TestCase):
    def setUp(self):
        self.meta = {
            "copies": {"CHECK": {"version": "TECH-v1", "wav": "x"}},
            "cards": {"CHECK": {"questions": ["q"]}},
            "questions": {"q": {"choices": {"maybe": "?"}}},
        }
        self.payload = dict(
            manifest=digest(canonical(self.meta)),
            copies=deepcopy(self.meta["copies"]),
            purpose="notes_only",
            schema="dialoglab-owner-listen/1",
            entries={
                "CHECK": {
                    "code": "CHECK",
                    "version": "TECH-v1",
                    "wav_sha256": "x",
                    "full": False,
                    "answers": {"q": "maybe"},
                    "comment": "ТЕСТ",
                    "when": "2026-01-01T10:00:00.010Z",
                }
            },
        )

    def export(self):
        return canonical(
            dict(sha256=digest(canonical(self.payload)), payload=self.payload)
        )

    def test_draft(self):
        self.assertEqual(check_export(self.export(), self.meta)["complete_notes"], 0)

    def test_wrong_version(self):
        self.payload["entries"]["CHECK"]["version"] = "TECH-v2"
        with self.assertRaises(ValueError):
            check_export(self.export(), self.meta)

    def test_hash_and_type(self):
        with self.assertRaises(ValueError):
            check_export(self.export().replace(b"maybe", b"other"), self.meta)
        self.payload["entries"]["CHECK"]["full"] = 1
        with self.assertRaises(ValueError):
            check_export(self.export(), self.meta)

    def test_unknown_and_extra(self):
        self.payload["entries"]["CHECK"]["answers"] = {"new": "maybe"}
        with self.assertRaises(ValueError):
            check_export(self.export(), self.meta)
        self.payload["entries"]["CHECK"]["answers"] = {}
        self.payload["entries"]["CHECK"]["grant"] = True
        with self.assertRaises(ValueError):
            check_export(self.export(), self.meta)

    def test_another_audio(self):
        self.payload["copies"]["CHECK"]["wav"] = "changed"
        with self.assertRaises(ValueError):
            check_export(self.export(), self.meta)
