"""Проверки S2 без назначения оценок. Для интеграционных проверок нужны закрытые версии."""

import csv
import io
import json
import random
import re
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch

import numpy as np

from research.intake.shevelev.corpus_audit import (
    build,
    check_zip,
    duplicates,
    flow,
    package,
)
from research.intake.shevelev.corpus_audit import (
    core as c,
)
from research.intake.shevelev.corpus_audit import (
    verify as v,
)


def unit(n, speaker, start, end, role="seller", part=1):
    return {
        "n": n,
        "speaker": speaker,
        "start": start,
        "end": end,
        "flags": [],
        "role": role,
        "norm": [str(n)],
        "part": part,
    }


def record():
    return {
        "code": "a",
        "bounds": [[0, 100], [100, 200]],
        "masks": [[35, 55], [90, 115]],
        "analysis": {"exclude_intervals": []},
        "excluded": False,
        "turns": [
            unit(1, "B", 1, 14, "other"),
            unit(2, "A", 16, 29),
            unit(3, "B", 32, 50, "client"),
            unit(4, "A", 36, 70),
            unit(5, "C", 70, 83, "client"),
            unit(6, "A", 114, 169, part=2),
        ],
    }


def observation():
    return {
        "code": "a",
        "role": "A",
        "role_in_copy": "clear",
        "form": "sale",
        "shape": "PFP",
        "obs": "PEEPNNEPP",
        "heard": "есть",
        "loss": "ограничение",
        "evidence": [{"span": [1, 30], "keys": "1237"}],
    }


class Boundaries(unittest.TestCase):
    def test_half_open(self):
        self.assertFalse(c.intersects([4, 8], [8, 12]))
        self.assertTrue(c.contained([5, 8], [[4, 8]]))
        self.assertFalse(c.contained([5, 9], [[4, 8], [8, 14]]))
        self.assertFalse(c.valid([False, 3], 12))
        self.assertFalse(c.valid([1, 1], 12))
        self.assertFalse(c.valid([0, 5.5], 12))
        self.assertEqual(c.merge([[15, 20], [5, 18], [5, 19], [20, 22]]), [[5, 22]])

    def test_no_bridge(self):
        r = record()
        self.assertEqual(
            c.partition(r["bounds"], r["masks"], [[50, 64]]),
            [[0, 35], [64, 90], [115, 200]],
        )
        self.assertEqual(c.partition(r["bounds"], [], []), r["bounds"])
        self.assertEqual(c.partition(r["bounds"], [[0, 200]], []), [])
        self.assertEqual(c.overlap_ms([[10, 30], [20, 50]], [15, 45]), 30)
        for masks in (
            [[12, 18], [18, 26]],
            [[1, 201]],
            [[19, 20], [1, 3]],
            [[12, 21], [14, 20]],
        ):
            with self.assertRaises(ValueError):
                c.partition(r["bounds"], masks, [])
        with self.assertRaises(ValueError):
            c.partition([[0, 40], [39, 100]], [], [])
        with self.assertRaises(ValueError):
            c.partition([[0, 40], [41, 100]], [], [])

    def test_partitions_against_bitmap(self):
        rng = random.Random(38491)
        bounds = [[0, 10], [10, 56], [56, 64]]

        def points(spans):
            return set().union(*(range(a, b) for a, b in spans))

        for _ in range(500):
            inp = [sorted(rng.sample(range(65), 2)) for _ in range(rng.randint(0, 6))]
            extra = [sorted(rng.sample(range(65), 2)) for _ in range(rng.randint(0, 2))]
            result = c.partition(bounds, c.merge(inp), extra)
            self.assertEqual(points(result), set(range(64)) - points(inp + extra))
            self.assertTrue(all(c.contained(x, bounds) for x in result))

    def test_more_conservative_windows(self):
        r = record()
        r["analysis"]["exclude_intervals"] = [[120, 125]]
        r["turns"][0]["flags"] = ["music"]
        with self.assertRaises(ValueError):
            c.time_policies(r, [])
        windows = c.time_policies(r, [["comment", 118, 134, ""]])
        self.assertLess(c.length(windows["timing"]), windows["previous_ms"])
        self.assertFalse(c.contained([116, 138], windows["timing"]))
        self.assertFalse(c.contained([1, 14], windows["strict"]))
        self.assertTrue(c.contained([1, 14], windows["timing"]))
        self.assertEqual(
            c.time_policies(r, [["comment", 118, 134, ""], ["speed", 40, 55, ""]])[
                "timing"
            ],
            [],
        )
        r["excluded"] = True
        self.assertEqual(c.time_policies(r, [["comment", 118, 134, ""]])["strict"], [])

    def test_first_voice_is_not_target(self):
        r = record()
        w = c.time_policies(r, [])["open_windows"]
        t = c.turn_coverage(r, "A", w)
        self.assertEqual(
            (t["seller_whole"], t["seller_turns"], t["first_matches"]), (1, 3, False)
        )
        self.assertEqual(t["seller_open_ms"], 13 + 15 + 54)
        self.assertIsNone(c.turn_coverage(r, None, w)["seller_turns"])
        self.assertIsNone(c.turn_coverage(r, None, w)["first_matches"])
        self.assertIsNone(c.turn_coverage(r, "A", [])["first_matches"])
        self.assertEqual(c.turn_coverage(r, "A", [])["seller_open_ms"], 0)

    def test_loss_on_mask(self):
        r = record()
        r["findings"] = [
            {"located_elsewhere": False, "span": [35, 46], "reason": "tone"},
            {"located_elsewhere": False, "span": [43, 55], "reason": "lexical_repeat"},
            {"located_elsewhere": True, "span": [0, 68], "reason": "pii"},
        ]
        edge = {
            "mask": [35, 55],
            "before": {"state": "context", "available": [0, 35]},
            "after": {"state": "context", "available": [55, 90]},
        }
        note = {"span": [35, 55], "effect": "R", "topic": "end", "why": "Повтор"}
        obs = c.describe_mask(r, edge, note, [[40, 50, ""]], "A")
        self.assertEqual(obs["speech_ms"], 20)
        self.assertEqual(obs["seller_ms"], 19)
        self.assertEqual(len(obs["potential_review"]), 1)
        self.assertNotIn("pii", obs["causes"])
        r["findings"][0]["span"] = [35, 42]
        with self.assertRaises(ValueError):
            c.describe_mask(r, edge, note, [], None)


class Decisions(unittest.TestCase):
    def test_e_requires_pair_and_role(self):
        item = observation()
        r = record()
        windows = c.time_policies(r, [])["open_windows"]
        c.validate_note(item, r, windows)
        self.assertEqual(c.assess(item, "published")[0], "contact")
        for wrong in (
            {"role": "B"},
            {"role_in_copy": "source_only"},
            {"shape": "PUL", "obs": "PEEPNNEEE"},
            {"form": "service"},
            {"obs": "PEEPNNEP0"},
            {"obs": "PEEPNNEPE"},
        ):
            with self.assertRaises(ValueError):
                c.validate_note(item | wrong, r, windows)
        for span in ([1, 36], [16, 21], [96, 112], [0, 200], [80, 220], [115, 162]):
            with self.assertRaises(ValueError):
                c.validate_note(
                    item | {"evidence": [{"span": span, "keys": "1237"}]}, r, windows
                )
        r["turns"][0].update(speaker="U")
        with self.assertRaises(ValueError):
            c.validate_note(item, r, windows)

    def test_split_without_mask(self):
        item = observation()
        r = record() | {"masks": []}
        windows = c.time_policies(r, [])["open_windows"]
        with self.assertRaises(ValueError):
            c.validate_note(
                item | {"evidence": [{"span": [67, 124], "keys": "1237"}]}, r, windows
            )
        with self.assertRaises(ValueError):
            c.validate_note(item | {"obs": "PEEPNNEPL"}, r, windows)

    def test_no_status_by_observation_alone(self):
        item = observation()
        for form in ("brief", "routing", "fragment"):
            self.assertEqual(c.assess(item | {"form": form}, "published")[0], "part")
        for code in ("PPEPNNEPP", "PEEPNNEPL", "PEEPNNEUP", "PEPPNNEPP"):
            self.assertEqual(c.assess(item | {"obs": code}, "published")[0], "part")
        for kw in ({"editorial": True}, {"speed": True}):
            self.assertEqual(c.assess(item, "published", **kw)[0], "part")
        self.assertEqual(c.assess(item, "excerpt")[0], "part")
        self.assertEqual(
            c.assess(item | {"role_in_copy": "unknown"}, "published")[0], "hold"
        )
        self.assertEqual(
            c.assess(item | {"form": "service"}, "published")[0], "service"
        )
        self.assertEqual(
            c.assess(item | {"form": "context"}, "published")[0], "context"
        )

    def test_origin_requires_evidence(self):
        base = {"kind": "calls", "seller_id": None, "origin": "проверочная покупка"}
        self.assertEqual(c.layer(base), "probe")
        self.assertEqual(
            c.layer(base | {"origin": "входящий Олегу звонок во время съёмки"}),
            "reserve",
        )
        for row in (base | {"origin": "?"}, base | {"seller_id": "SH-presenter"}):
            with self.assertRaises(ValueError):
                c.layer(row)

    def test_bridge_through_other_rows(self):
        rows = [
            {
                "code": k,
                "group": g,
                "campaign": m,
                "seller_id": u,
                "video": p,
                "layer": stratum,
                "author_link": h,
            }
            for k, g, m, u, p, stratum, h in [
                ("1", "b", "m", "s", "a", "sell", False),
                ("2", "b", None, "s", "a", "sell", False),
                ("3", "c", None, "s", "b", "sell", False),
                ("4", "d", None, None, "q", "probe", True),
                ("5", "e", None, None, "q", "reserve", False),
                ("6", "f", None, None, "r", "probe", False),
            ]
        ]
        self.assertEqual(c.group_sensitivity(rows)["with_video"], [3, 2, 1])
        self.assertEqual(c.group_sensitivity(rows)["explicit_buyer_links"], [5, 1])
        self.assertEqual(c.group_sensitivity(rows)["possible_shared_buyer"], [6])
        self.assertEqual(c.group_sensitivity(rows)["episode"], [2, 1, 1, 1, 1])
        self.assertEqual(c.group_sensitivity(rows[::-1]), c.group_sensitivity(rows))

    def test_distinct_visibility(self):
        empty = [{"obs": x * 9} for x in c.VIS]
        for vals in c.coverage(empty).values():
            self.assertEqual(vals, dict.fromkeys(c.VIS, 1))


class Provenance(unittest.TestCase):
    def test_tamper(self):
        src = bytes(range(128))
        copy = src[:32] + bytes(64) + src[96:]
        v.compare_pcm(copy, src, [[1, 3]])
        v.compare_pcm(src, src, [])
        for change in (
            bytes(len(src)),
            src,
            copy[:-1],
            copy[:-1] + b"\x00",
            copy[:55] + b"\x08" + copy[56:],
        ):
            with self.assertRaises(ValueError):
                v.compare_pcm(change, src, [[1, 3]])
        for mask in ([[0, 9]], [[1, 2], [2, 3]], [[0, 0]], [[1.0, 3.0]]):
            with self.assertRaises(ValueError):
                v.compare_pcm(copy, src, mask)

    def test_pcm_envelope(self):
        def container(hz):
            b = io.BytesIO()
            with wave.open(b, "wb") as f:
                f.setparams((1, 2, hz, 0, "NONE", ""))
                f.writeframes(bytes(320))
            return b.getvalue()

        raw = container(16000)
        self.assertEqual(v.pcm(raw), bytes(320))
        for other in (raw + b"trailing", raw[:-30], container(8000)):
            with self.assertRaises(ValueError):
                v.pcm(other)

    def test_receipt_identity_and_ranges(self):
        signal = bytes(range(160))
        row = {
            "code": "x",
            "source": "copy",
            "length": 5,
            "span": [0, 5],
            "bytes": 204,
            "utc": "2026-12-25T10:00:00+00:00",
            "sha256": "test",
            "pcm": v.digest(signal),
        }
        found = v.verify_ranges("x", [row, row], {"copy": ("test", signal)})
        self.assertEqual(found["copy"], [[0, 5]])
        v.verify_coverage(found, 5, [])
        for changes in (
            {"span": [1, 5]},
            {"span": [0, 6]},
            {"pcm": ""},
            {"sha256": "x"},
            {"source": "source"},
            {"utc": "2026-12-25"},
            {"bytes": 200},
        ):
            with self.assertRaises(ValueError):
                v.verify_ranges("x", [row | changes], {"copy": ("test", signal)})
        for zones in (
            {"copy": [[0, 4]], "source": [[0, 5]]},
            found | {"source": [[1, 3]]},
            found,
        ):
            with self.assertRaises(ValueError):
                v.verify_coverage(zones, 5, [[1, 4]])

    def test_repeated_text_boundaries(self):
        words = [unit(i, "A", i, i + 1) for i in range(9)]
        repeated = duplicates.repeated_text({"a": words, "b": words})
        self.assertEqual(repeated[0]["shared_windows"], 2)
        self.assertEqual(
            duplicates.repeated_text(
                {
                    "a": words,
                    "b": [t | {"part": int(i > 4)} for i, t in enumerate(words)],
                }
            ),
            [],
        )
        self.assertEqual(
            duplicates.repeated_text(
                {"a": words, "b": [t | {"speaker": "U"} for t in words]}
            ),
            [],
        )

    def test_silence_rejected(self):
        self.assertEqual(duplicates.align(np.zeros(100), np.zeros(100)), 0)
        self.assertEqual(
            duplicates.screening({"x": (bytes(32 * 6000), [[0, 6000]])})["queries"], 0
        )
        self.assertEqual(
            duplicates.screening({"x": (bytes(32 * 6000), [[0, 3000], [3000, 6000]])})[
                "parts_indexed"
            ],
            0,
        )

    def test_closed_inventory(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(v, "AREA", Path(temp)):
            for name in ("notes", "receipts", "checks"):
                (v.AREA / name).mkdir()
            inp = v.AREA / "notes/sample.json"
            inp.write_text("{}")
            key = v.freeze()
            v.verify_inventory(key)
            with self.assertRaises(FileExistsError):
                v.freeze()
            inp.write_text("[]")
            with self.assertRaises(ValueError):
                v.verify_inventory(key)
            inp.write_text("{}")
            (v.AREA / "checks/extra.jsonl").write_text("extra")
            with self.assertRaises(ValueError):
                v.verify_inventory(key)

    def test_no_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp).resolve() / "version"
            with self.assertRaises(ValueError):
                build.publish(out, {"a": b"a"}, True)
            with self.assertRaises(ValueError):
                build.publish(out, {"../a": b"a"}, False)
            build.publish(out, {"a": b"a"}, False)
            build.publish(out, {"a": b"a"}, True)
            with self.assertRaises(ValueError):
                build.publish(out, {"a": b"b"}, False)
            self.assertEqual((out / "a").read_bytes(), b"a")
            alias = out.parent / "alias"
            alias.symlink_to(out)
            with self.assertRaises(ValueError):
                build.publish(alias, {"a": b"a"}, True)

    def test_csv_and_public_summary(self):
        raw = build.csv_bytes([{"name": "  =1+1", "note": "a;b"}])
        restored = next(
            csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")
        )
        self.assertEqual(restored["name"], "'  =1+1")
        self.assertEqual(restored["note"], "a;b")
        summary = v.read(build.PUBLIC)
        for key in (
            "norm",
            "text",
            "id",
            "seller_id",
            "records",
            "turns",
            "paths",
            "sha256",
            "answers",
            "recipient",
            "reviewer",
            "spans",
        ):
            self.assertNotIn('"' + key + '":', json.dumps(summary))
        for field in ("released", "expert_forms", "human_qc_issued"):
            self.assertEqual(summary[field], 0)
        self.assertFalse(summary["protected_test"])
        self.assertEqual(summary["cz"]["received"], 0)
        self.assertIsNone(summary["cz"]["unique_available"])
        for group, status in summary["sh"].items():
            self.assertEqual(sum(status["selection"].values()), status["contacts"])
            for freq in summary["visibility"][group].values():
                self.assertEqual(sum(freq.values()), status["contacts"])


@unittest.skipUnless(
    (v.AREA / "evidence.sha256.json").exists() and build.RESULT.is_dir(),
    "Только закрытая версия S2-corpus-audit",
)
class LocalVersion(unittest.TestCase):
    def test_all_anchors(self):
        data = v.read(build.RESULT / "registry.json")
        self.assertEqual(len(data["records"]), 53)
        for r in data["records"][:47]:
            self.assertEqual(len(r["support"]), 9)
            windows = r["timing_policy"]["open_windows"]
            for key, item in enumerate(r["support"]):
                self.assertEqual(item["state"], r["obs"][key])
                if item["state"] == "E":
                    self.assertTrue(
                        item["spans"] and all(z["both"] for z in item["spans"])
                    )
                for z in item["spans"]:
                    self.assertTrue(c.contained(z["span"], windows))
                    self.assertTrue(
                        c.contained(z["span"], [r["bounds"][z["part"] - 1]])
                    )
            for win in r["timing_policy"]["strict"]:
                self.assertTrue(c.contained(win, r["timing_policy"]["timing"]))
            self.assertEqual(r["muted_ms"], sum(m["duration_ms"] for m in r["masks"]))
            self.assertNotIn("text", r)
            self.assertNotIn("outcome", r)

    def test_decisive_cases(self):
        data = v.read(build.RESULT / "registry.json")
        r = {row["code"]: row for row in data["records"]}
        self.assertEqual(r["T33"]["episode_order"], ["T35", "T34", "T33"])
        self.assertEqual(r["T40"]["episode_order"], ["T40", "T39"])
        for code in ["T34", "T35"]:
            self.assertEqual(r[code]["level"], "service")
            self.assertIsNone(r[code]["seller"])
        for code in ["T33", "T40"]:
            self.assertEqual(r[code]["level"], "part")
        for code in ["T04", "T18", "T20"]:
            self.assertEqual(r[code]["seller"], "C")
        for code in ["T04", "T05"]:
            self.assertTrue(r[code]["copy_alert"])
        self.assertEqual(r["T29"]["group"], r["T47"]["group"])
        self.assertEqual(r["T29"]["role_in_copy"], "source_only")
        self.assertEqual(r["T46"]["role_in_copy"], "unknown")
        for k in ("T32", "T36", "T38"):
            self.assertEqual(r[k]["timing_ms"], 0)
        self.assertFalse(
            c.contained([114450, 114800], r["T05"]["timing_policy"]["timing"])
        )
        self.assertEqual(r["T05"]["previous_ms"] - r["T05"]["timing_ms"], 850)
        self.assertEqual(
            [r[f"T{i}"]["channel"] for i in range(48, 53)], [1, 1, 0, 1, 1]
        )

    def test_positive_pcm(self):
        blob = v.pcm((v.IN / "T00/0.wav").read_bytes())
        control = duplicates.control(blob)
        self.assertEqual(len(control["matched_pairs"]), 1)
        self.assertGreater(control["matched_pairs"][0]["correlation"], 0.99)


class Outputs(unittest.TestCase):
    def test_only_allowed_files(self):
        for filename in (
            "v1/registry.json",
            "evidence/receipts/T01.jsonl",
            check_zip.REPORT,
        ):
            self.assertTrue(check_zip.allowed(filename))
        for filename in (
            "private/audio.flac",
            "turns.txt",
            "candidate.wav",
            "v1/../a",
            "../README.txt",
            "v1/record.json",
            "evidence/notes/people.json",
            "/README.txt",
        ):
            with self.assertRaises(ValueError):
                package.compressed({filename: b""})

    def test_reject_modified_zip(self):
        raw = package.compressed({"README.txt": b"summary"})
        self.assertEqual(check_zip.archive_files(raw)["README.txt"], b"summary")
        modified = io.BytesIO()
        with zipfile.ZipFile(modified, "w") as archive:
            archive.writestr("README.txt", b"data")
            archive.writestr(
                "SHA256SUMS.txt", check_zip.archive_files(raw)["SHA256SUMS.txt"]
            )
        with self.assertRaises(ValueError):
            check_zip.archive_files(modified.getvalue())

    def test_public_provenance(self):
        raw = flow.PUBLIC_FLOW.read_bytes()
        self.assertEqual(v.digest(raw), check_zip.FLOW_DIGEST)
        self.assertEqual(v.checksum(build.PUBLIC), check_zip.SUMMARY_DIGEST)
        for trail in [
            ("audio", "muted_samples"),
            ("audio", "masked_effects", "H"),
            ("visibility", "main", "K8", "N"),
            ("visibility_contact", "sell", "K1", "P"),
            ("sh", "main", "shape", 0, "F"),
            ("by_unit", "probe", "K6", "episodes"),
            ("selection", "contact", "publication_components"),
        ]:
            summary = v.read(build.PUBLIC)
            z = summary
            for key in trail[:-1]:
                z = z[key]
            z[trail[-1]] += 1
            with self.subTest(field=trail), self.assertRaises(ValueError):
                flow.check_aggregates(summary, raw)

    def test_report_and_guide(self):
        docs = [package.HERE / "README.md", build.PUBLIC.with_suffix(".md")]
        for doc in docs:
            local = package.booklet(doc).decode()
            links = {
                k
                for k in re.findall(r"\]\(([^)]+)\)", local)
                if not k.startswith("https://")
            }
            self.assertEqual(
                links,
                {
                    "v1/summary.json",
                    "flow.csv",
                    "report.md" if doc == docs[0] else "method.md",
                },
            )
        summary = v.read(build.PUBLIC)
        lines = docs[-1].read_text(encoding="utf-8").splitlines()
        tables = [
            [cell.strip() for cell in line.split("|")[1:-1]]
            for line in lines
            if line.startswith("|")
        ]
        cells = [
            row
            for row in tables
            if row and re.match("K[1-8] |Позиция в финале", row[0])
        ]
        self.assertEqual(len(cells), len(c.FIELDS))
        for key, row in zip(c.FIELDS, cells, strict=True):
            vis = summary["visibility"]
            self.assertEqual(
                list(map(int, row[1:])),
                [vis["total"][key][flag] for flag in "EPLUNX"]
                + [vis[k][key]["E"] for k in ("sell", "probe", "reserve")]
                + [summary["visibility_contact"]["main"][key]["E"]],
            )
        flow_table = [
            row
            for row in tables
            if len(row) == 8
            and row[1].isdigit()
            and "," in row[-1]
            and "%" not in row[-1]
        ]
        orders = (
            "inventoried",
            "inventoried",
            "clear",
            "contact",
            "visible_finish",
            "both_edges",
        )
        counts = {
            (z["filter"], z["stratum"]): z
            for z in csv.DictReader(io.StringIO(flow.PUBLIC_FLOW.read_text()))
        }
        self.assertEqual(len(flow_table), len(orders))
        for j, (rule, row) in enumerate(zip(orders, flow_table, strict=True)):
            x = counts[rule, "main" if j else "total"]
            self.assertEqual(
                row[1:4], [x[k] for k in ("records", "episodes", "linked_sets")]
            )
            self.assertEqual(
                [int(val.replace(" ", "").replace(",", "")) * 10 for val in row[4:]],
                [
                    int(x[k])
                    for k in ("duration_ms", "muted_ms", "open_ms", "strict_ms")
                ],
            )

    @unittest.skipUnless(
        (build.RESULT / "registry.json").is_file(), "Только закрытая версия"
    )
    def test_report_groups_and_phases(self):
        main = v.read(build.RESULT / "registry.json")["records"][:47]
        rows = [r for r in main if r["layer"] != "reserve"]
        self.assertEqual(
            [r["code"] for r in rows if r["shape"] == "FFF"], ["T00", "T04", "T20"]
        )
        self.assertEqual(sum(set(r["shape"]) <= set("FP") for r in rows), 28)
        self.assertFalse(any(r["level"] == "contact" and not r["masks"] for r in main))
        report = build.PUBLIC.with_suffix(".md").read_text(encoding="utf-8")
        rows = [
            row
            for row in report.splitlines()
            if row.startswith("|")
            and row.count("|") == 5
            and len(re.findall(r"T\d\d", row)) > 1
        ]
        for group, text in zip(("sell", "probe", "reserve"), rows, strict=True):
            for level, cell in zip(
                ("contact", "part", "out"), text.split("|")[2:5], strict=True
            ):
                expected = [
                    r["code"]
                    for r in main
                    if r["layer"] == group
                    and (
                        ("out" if r["level"] in ("hold", "service") else r["level"])
                        == level
                    )
                ]
                self.assertEqual(re.findall(r"T\d\d", cell), expected)

    def test_incomplete_or_repacked(self):
        with self.assertRaisesRegex(ValueError, "Неполный комплект"):
            check_zip.verify(package.compressed({"README.txt": b"summary"}))
        with self.assertRaisesRegex(ValueError, "Версия таблиц"):
            check_zip.verify(
                package.compressed(
                    dict.fromkeys(
                        [
                            check_zip.BOOK,
                            check_zip.REPORT,
                            "README.txt",
                            "method.md",
                            "report.md",
                            "check_zip.py",
                            "v1/SHA256SUMS.txt",
                            "flow.csv",
                            "evidence/evidence.sha256.json",
                        ],
                        b"test",
                    )
                )
            )

    def test_public_cross_checks(self):
        summary = v.read(build.PUBLIC)
        raw = flow.PUBLIC_FLOW.read_bytes()
        self.assertEqual(flow.check_aggregates(summary, raw), 140)
        with self.assertRaises(ValueError):
            flow.check_aggregates(summary, raw.replace(b",4207810,", b",4207811,", 1))
        with self.assertRaises(ValueError):
            flow.check_aggregates(summary, raw + raw.splitlines(keepends=True)[1])

    @unittest.skipUnless(build.RESULT.is_dir(), "Только закрытая версия")
    def test_recount_without_audio(self):
        real = v.read(build.RESULT / "registry.json")
        self.assertEqual(flow.recount(real), flow.PUBLIC_FLOW.read_bytes())
        for attr, value in [
            ("level", "hold"),
            ("component", "x"),
            ("obs", "E"),
            ("seller", "X"),
            ("duration_ms", 1),
        ]:
            alt = v.read(build.RESULT / "registry.json")
            alt["records"][0][attr] = value
            with self.assertRaises(ValueError):
                flow.recount(alt)
        real["records"][0]["support"][0]["spans"][0]["span"] = [10, 151000]
        with self.assertRaises(ValueError):
            flow.recount(real)


if __name__ == "__main__":
    unittest.main()
