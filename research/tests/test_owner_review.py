"""Адаптер владельца на технических данных. Не открывает закрытую область."""

import io
import json
import sqlite3
import sys
import tempfile
import unittest
import wave
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "intake/shevelev/owner"))
import build_owner as build
import owner_inputs as inputs
import owner_review as review


def checksum(data):
    return sha256(data).hexdigest()


def turn(n, start, end, role, text="фрагмент", flags=()):
    return {
        "n": n,
        "start": start,
        "end": end,
        "role": role,
        "speaker": "ABCD"[n],
        "part": 1,
        "text": text,
        "norm": inputs.norm(text),
        "flags": list(flags),
    }


def example():
    # Нулевой буфер с контрольными байтами по обе стороны границ карточки.
    pcm = bytearray(4000 * 32)
    for ms in (799, 800, 999, 1000, 1999, 2000, 2999, 3000, 3199, 3200):
        pcm[32 * ms] = 1
    raw = bytes(pcm)
    sample = checksum((inputs.LOCK + "T99").encode())[:10]
    keys = ["T99-0", "T99-1"]
    windows = [
        {
            "n": i,
            "key": key,
            "start": 1000 + i * 1000,
            "end": 2000 + i * 1000,
            "part": 1,
            "rows": [i, i + 1],
            "listen": [800 + i * 1000, 2200 + i * 1000],
            "decision": {"question": True},
            "reference": i == 1,
            "risks": [],
            "sample": False,
        }
        for i, key in enumerate(keys)
    ]
    turns = [
        turn(0, 1200, 1900, "seller"),
        turn(1, 1700, 2200, "other"),
        turn(2, 2050, 2600, "client"),
        turn(3, 3400, 3700, "seller"),
    ]
    part = {
        "number": 1,
        "mode": "auto",
        "cluster_roles": {"auto": {}, "two": {}},
        "turns": [],
    }
    source = {
        "parts": [
            {"number": 1, "start": 0, "end": 4000, "clusters": {"auto": [], "two": []}}
        ]
    }
    r = {
        "id": "TECH",
        "group": "group",
        "kind": "calls",
        "code": "T99",
        "sha": ["a" * 64],
        "oldsha": "b" * 64,
        "bounds": [[0, 4000]],
        "windows": windows,
        "turns": turns,
        "qc": [part],
        "media": None,
        "questions": [
            {"start": 1000, "end": 3000, "part": 1, "refs": [0, 1], "rows": [0, 1, 2]}
        ],
        "A": [],
        "B": [],
        "H": [],
        "excluded": False,
    }
    mapping = {
        "code": "T99",
        "call_id": "TECH",
        "case_group": "group",
        "source_flac_sha256": "a" * 64,
        "planned_reference_sample": sample,
        "window_keys": keys[:],
        "card_id": "Q07",
        "part": 1,
        "core_ms": [1000, 3000],
        "context_ms": [800, 3200],
        "focus_ms": [1200, 2600],
        "context_intersection_with_planned_reference_ms": 1000,
    }
    card = {
        "id": "Q07",
        "code": "T99",
        "keys": keys[:],
        "part": 1,
        "index": 0,
        "answer": "test",
        "opts": ["test"],
        "short": None,
        "full": None,
        "start": 1000,
        "end": 3000,
        "audioStart": 800,
        "audioEnd": 3200,
        "focus": [400, 1800],
        "focusInSourceMs": [1200, 2600],
        "reservedSample": sample,
        "overlap": True,
        "pcmSha256": checksum(raw[800 * 32 : 3200 * 32]),
    }
    return r, mapping, card, raw, source


class Bindings(unittest.TestCase):
    def test_lock_recomputed_and_aligned_across_inputs(self):
        machine = {
            "method": "dl-full-1",
            "format": "DialogLab-full-machine-1",
            "missing": [],
        }
        lock = checksum(inputs.enc(machine))
        machine["lock"] = lock
        mapping = {"lock": lock, "method": "dl-full-1"}
        q = {
            "lock": lock,
            "version": "dl-full-1",
            "format": "DialogLab-quick-questions-recovered-1",
            "blind": False,
            "humanQC": False,
            "assessment": {"appliedToCorpus": False},
        }
        h = {"lock": lock, "format": "DialogLab-reference-1"}
        args = (machine, mapping, q, h)
        with patch.object(inputs, "LOCK", lock):
            inputs.identity(*args)
            for i in range(len(args)):
                altered = deepcopy(args)
                altered[i]["lock"] = "0" * 64
                with self.subTest(i=i), self.assertRaisesRegex(ValueError, "lock"):
                    inputs.identity(*altered)
            with self.assertRaisesRegex(ValueError, "source status"):
                inputs.identity(machine, mapping, dict(q, humanQC=True), h)
            with self.assertRaisesRegex(ValueError, "lock"):
                inputs.identity(dict(machine, extra=1), mapping, q, h)

    def test_q07_common_turn_counted_once_and_context_hash(self):
        r, x, c, raw, _ = example()
        self.assertEqual(inputs.join_card(r, x, c, raw), [0, 1, 2])
        for wrong in (
            x["source_flac_sha256"],
            checksum(raw[1000 * 32 : 3000 * 32]),
            checksum(b"RIFF" + raw[800 * 32 : 3200 * 32]),
        ):
            with self.assertRaisesRegex(ValueError, "clip pcm"):
                inputs.join_card(r, x, dict(c, pcmSha256=wrong), raw)
        # Пересечение со слепой выборкой не означает одновременную речь.
        with self.assertRaisesRegex(ValueError, "exposure"):
            inputs.join_card(r, x, dict(c, overlap=False), raw)

    def test_reject_unknown_key_and_wrong_turn_links(self):
        r, x, c, raw, _ = example()
        c["keys"][1] = x["window_keys"][1] = "T99-7"
        with self.assertRaisesRegex(ValueError, "window"):
            inputs.join_card(r, x, c, raw)
        for field, value, error in [("refs", [1], "refs"), ("rows", [0, 2], "turns")]:
            r, x, c, raw, _ = example()
            r["questions"][0][field] = value
            with self.assertRaisesRegex(ValueError, error):
                inputs.join_card(r, x, c, raw)

    def test_reject_wrong_times_source_part_or_answer(self):
        for field, value, error in [
            ("call_id", "group", "call"),
            ("source_flac_sha256", "c" * 64, "call"),
            ("part", 2, "identity"),
            ("core_ms", [1001, 3000], "core"),
            ("context_ms", [801, 3200], "context"),
            ("focus_ms", [1201, 2600], "focus"),
        ]:
            r, x, c, raw, _ = example()
            x[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                inputs.join_card(r, x, c, raw)
        for bad in ({"index": False}, {"short": False}, {"answer": "other"}):
            with self.assertRaisesRegex(ValueError, "answer"):
                inputs.join_card(r, x, dict(c, **bad), raw)
        r["windows"][1]["start"] += 1
        with self.assertRaisesRegex(ValueError, "gap"):
            inputs.join_card(r, x, c, raw)

    def test_pilot_absolute_seconds_and_independent_versions(self):
        r, x, _, _, _ = example()
        x.update(
            sample=x["planned_reference_sample"],
            bounds_ms=[2000, 3000],
            window_key="T99-1",
            lines=1,
        )
        r["A"] = [turn(0, 1950, 2300, "client", "иной")]
        before = deepcopy(r)
        p = inputs.compare_reference(r, x, "2.050 | 2.200 | A | client | фрагмент")
        self.assertEqual(p["primary"][0]["start"], 2050)
        self.assertEqual(p["A"]["boundary"], [0])
        self.assertTrue(p["A"]["changes"])
        self.assertEqual(p["M"]["links"][0]["intersections_ms"], [[1, 150], [2, 150]])
        self.assertEqual(r, before)
        with self.assertRaisesRegex(ValueError, "absolute intervals"):
            inputs.compare_reference(r, x, "0.050 | 0.200 | A | client | фрагмент")


class Derived(unittest.TestCase):
    def setUp(self):
        self.r, self.mapping, self.card, self.raw, self.source = example()

    def overlay(self, case, targets, spans=(), **extra):
        r = self.r
        before = deepcopy(r)
        c = dict(self.card, id=case, **extra)
        rows = inputs.join_card(r, dict(self.mapping, card_id=case), c, self.raw)
        evidence = {
            "cards": {case: {"targets": targets, "record": "T99", "span": [800, 3200]}},
            "mask": {"T99": list(spans)},
            "control": {},
            "lock": inputs.LOCK,
        }
        result, safe = review.derivative(
            r, self.raw, self.source, [(c, rows)], set(), evidence
        )
        self.assertEqual(r, before)
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["confirmations"], [])
        self.assertFalse(result["released"])
        self.assertEqual(len(result["changes"]), 1)
        change = result["changes"][0]
        self.assertFalse(change["human_qc"])
        return result, safe, change

    def test_q01_no_inferred_agreement(self):
        self.r["turns"][0] = turn(
            0, 1200, 1900, "seller", "[неразборчиво] тест", ["unclear"]
        )
        out, _, change = self.overlay("Q01", [0])
        self.assertEqual(out["turns"][0]["text"], "не тест")
        self.assertFalse(change["interpretation"]["use_as_agreed_value"])
        self.assertEqual(change["delta"][0]["before"], self.r["turns"][0])

    def test_q02_editorial_excluded_from_both_sides(self):
        out, _, c = self.overlay("Q02", [0, 1, 2])
        self.assertEqual(out["turns"][1]["layer"], "editorial_comment")
        self.assertFalse(out["turns"][1]["participant"])
        self.assertEqual(out["analysis"]["participant_turns_provisional"], [3])
        self.assertEqual(out["analysis"]["exclude_intervals"], [[1700, 2200]])
        self.assertTrue(
            all(not t["participation_measurable"] for t in out["turns"][:3])
        )
        self.assertIsNone(c["interpretation"]["participant_interruptions"])
        self.assertTrue(all("editorial" in w["risks"] for w in out["windows"]))

    def test_q05_amount_never_replaces_quantity(self):
        self.r["turns"][2]["flags"] = ["unclear", "overlap"]
        out, _, c = self.overlay("Q05", [0, 2], text="123")
        self.assertEqual(
            c["interpretation"],
            {"price_note_for_turn": 0, "quantity": None, "unit": None},
        )
        self.assertEqual(out["turns"][2]["text"], "[неразборчиво]")
        self.assertEqual(out["turns"][2]["norm"], [])
        self.assertEqual([x["n"] for x in c["delta"]], [2])
        self.r["turns"][2]["flags"] = []
        with self.assertRaisesRegex(ValueError, "quantity anchor"):
            self.overlay("Q05", [0, 2])

    def test_q03_q04_q06_interpretation_only(self):
        for case, unknown in [
            ("Q03", ["currency"]),
            ("Q04", ["order", "additional_service"]),
            ("Q06", ["agreement", "action"]),
        ]:
            out, _, c = self.overlay(
                case, [0], text="111 222" if case == "Q03" else "тест"
            )
            self.assertEqual(out["turns"], self.r["turns"])
            self.assertEqual(c["delta"], [])
            self.assertEqual(c["applied"], "interpretation")
            self.assertNotIn("outcome", c["interpretation"])
            for key in unknown:
                self.assertIsNone(c["interpretation"][key])
            if case == "Q03":
                self.assertFalse(c["interpretation"]["second_independently_verified"])

    def test_no_redaction_with_empty_duplicate_or_unlinked_targets(self):
        for targets in ([], [1, 1], [3]):
            with self.subTest(targets=targets), self.assertRaises(ValueError):
                self.overlay("Q07", targets, [[0, 4000]])

    def test_mask_must_cover_all_targets_and_hide_touched_neighbors(self):
        for case in ("Q07", "Q08", "Q09"):
            with self.assertRaisesRegex(ValueError, "incomplete redaction"):
                self.overlay(case, [0, 2], [[1200, 2599]])
            out, safe, c = self.overlay(case, [0, 2], [[1200, 2000], [1900, 2600]])
            self.assertEqual(c["masks"], [[1200, 2600]])
            self.assertEqual(out["masked_turns"], [0, 1, 2])
            self.assertEqual([t["text"] for t in safe], ["[скрыто]"] * 3 + ["фрагмент"])
            self.assertTrue(
                all(
                    set(t) == {"n", "part", "start", "end", "role", "text"}
                    for t in safe
                )
            )
            self.assertEqual(out["turns"][0]["text"], "фрагмент")
            self.assertEqual(c["keys"], ["T99-0", "T99-1"])

    def test_repeated_marker_and_control_replay(self):
        self.r["turns"][0]["text"] = "адрес Меткатест"
        self.r["turns"][3]["text"] = "меткатест"
        hits, _ = review.screen(self.r, self.raw, review.risk_words([self.r]), [])
        self.assertTrue(
            any(h["n"] == 3 and h["reason"] == "lexical_repeat" for h in hits)
        )
        w = self.r["windows"][0]
        w["sample"] = True
        with self.assertRaisesRegex(ValueError, "control replay"):
            review.screen_windows(self.r, [], [], {"control": {}})
        ev = {"control": {w["key"]: {"span": w["listen"]}}}
        windows = review.screen_windows(self.r, [], [], ev)
        self.assertEqual(sum(bool(t["control"]) for t in windows), 1)

    def test_pcm_boundaries_channels_duration_and_outside_bytes(self):
        original = self.raw
        masks = [[800, 1000], [2000, 3200]]
        wav = inputs.candidate(original, masks, 4)
        with wave.open(io.BytesIO(wav)) as reader:
            self.assertEqual(reader.getparams()[:4], (1, 2, 16000, 64000))
            decoded = reader.readframes(64000)
        expected = bytearray(original)
        for a, b in masks:
            self.assertTrue(any(original[a * 32 : b * 32]))
            expected[a * 32 : b * 32] = bytes(32 * (b - a))
        self.assertEqual(decoded, expected)
        self.assertEqual(inputs.candidate(original, masks, 4), wav)
        for rejected in ([[-1, 10]], [[0, 4001]], [[0, 20], [19, 30]], [[1, 1]]):
            with self.assertRaises(ValueError):
                inputs.candidate(original, rejected, 4)
        with self.assertRaisesRegex(ValueError, "WAV"):
            inputs.candidate(original, masks, 3)

    def test_repeated_derivation_no_duplicates_or_false_admission(self):
        self.r["excluded"] = True
        first = self.overlay("Q07", [1], [[1700, 2200]])
        second = self.overlay("Q07", [1], [[1700, 2200]])
        self.assertEqual(inputs.enc(first), inputs.enc(second))
        row = build.registry(self.r, first[0])
        self.assertEqual(row["assisted"], 1)
        self.assertEqual(row["muted_ms"], 500)
        self.assertFalse(row["admitted"])
        self.assertEqual((row["rights"], row["qc"]), ("hold", "pending"))
        self.assertEqual(row["acoustic"], "excluded_speed")
        self.assertFalse(first[0]["analysis"]["natural_dynamics"])


class History(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.machine = {"lock": inputs.LOCK, "records": [example()[0]]}

    def test_newer_qc_revision_is_a_conflict_and_read_only(self):
        path = self.root / "revisions.sqlite3"
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE revisions (source TEXT, rev INTEGER, parts TEXT)")
            db.execute("INSERT INTO revisions VALUES (?,2,?)", ("b" * 64, "[]"))
            db.commit()
        before = path.read_bytes()
        audit = inputs.audit_returns(self.machine, [path, path])
        self.assertEqual(
            audit[0]["versions"], [{"code": "T99", "revision": 2, "changed": True}]
        )
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            inputs.guard(audit)
        self.assertEqual(before, path.read_bytes())
        Path(str(path) + "-wal").touch()
        with self.assertRaisesRegex(ValueError, "Active QC"):
            inputs.audit_returns(self.machine, [path])

    def test_native_mark_requires_reconciliation_even_without_edit(self):
        path = self.root / "review.json"
        payload = inputs.enc(
            {"lock": inputs.LOCK, "edits": {}, "marks": {"T99-0": "keep"}}
        )
        path.write_bytes(
            inputs.enc(
                {
                    "format": "DialogLab-owner-1",
                    "payload": payload.decode(),
                    "checksum": checksum(payload),
                }
            )
        )
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            inputs.guard(inputs.audit_returns(self.machine, [path]))
        self.assertEqual(before, path.read_bytes())

    def test_no_done_marker_before_independent_decode(self):
        folder = self.root / "T99"
        wav = inputs.candidate(example()[3], [[800, 1000]], 4)
        path = folder / "candidate.wav"
        marker = folder / "done.json"
        files = {"candidate.wav": wav, "record.json": b"{}"}
        with (
            patch.object(build.subprocess, "check_output", return_value=b"damaged"),
            self.assertRaisesRegex(ValueError, "independent decode"),
        ):
            build.commit_record(folder, files, 4)
        self.assertFalse(marker.exists())
        self.assertEqual(path.read_bytes(), wav)
        with wave.open(str(path)) as reader:
            pcm = reader.readframes(reader.getnframes())
        with patch.object(build.subprocess, "check_output", return_value=pcm) as decode:
            build.commit_record(folder, files, 4)
        decode.assert_called_once()
        self.assertIn(str(path), decode.call_args.args[0])
        self.assertEqual(
            json.loads(marker.read_bytes())["candidate.wav"], checksum(wav)
        )

    def test_stop_resume_replay_and_refuse_overwrite(self):
        folder = self.root / "T99"
        files = {"record.json": b"{}", "audit.json": b"[]"}
        emit = build.emit

        def interrupted(path, data):
            if path.name == "audit.json":
                raise InterruptedError()
            emit(path, data)

        with (
            patch.object(build, "emit", side_effect=interrupted),
            self.assertRaises(InterruptedError),
        ):
            build.commit(folder, files)
        self.assertFalse((folder / "done.json").exists())

        def snapshot():
            return {
                f.name: (f.read_bytes(), f.stat().st_mtime_ns) for f in folder.iterdir()
            }

        previous = snapshot()
        result = build.commit(folder, files)
        complete = snapshot()
        self.assertEqual(complete["record.json"], previous["record.json"])
        self.assertEqual(
            json.loads(complete["done.json"][0]),
            {k: checksum(v) for k, v in files.items()},
        )
        self.assertEqual(build.commit(folder, files), result)
        self.assertEqual(snapshot(), complete)
        self.assertEqual(build.commit(self.root / "fresh", files), result)
        with self.assertRaisesRegex(ValueError, "differs"):
            build.commit(folder, files | {"record.json": b"[0]"})
        self.assertEqual(snapshot(), complete)


if __name__ == "__main__":
    unittest.main()
