"""Проверки S2 v2. Нет генерации разговоров, запуска сервера или заполнения реальных ответов."""

import copy
import io
import itertools
import json
import unittest
from pathlib import Path

from research.annotation.comparison import schema
from research.intake.shevelev.corpus_audit_v2 import (
    check_zip,
    compute,
    features,
    package,
    plans,
    recount,
    registry,
    tables,
)
from research.intake.shevelev.corpus_audit_v2 import evidence as e


class Units(unittest.TestCase):
    def test_numeric_zero_is_present(self):
        self.assertEqual(
            features.count([{}, {"x": None}, {"x": 0}], "x"),
            {"present": 1, "missing": 2, "total": 3},
        )
        for v in (False, float("nan"), "0"):
            with self.assertRaises(ValueError):
                features.count([{"x": v}], "x")

    def test_signal_unchanged_outside_and_corrupt_mask(self):
        original = b"\1\0" * 16 * 3
        candidate = original[:32] + bytes(32) + original[-32:]
        inside = e.compare(candidate, original, [1, 2], [[1, 2]])
        self.assertEqual((inside["copy_nonzero"], inside["source_nonzero"]), (0, 16))
        self.assertTrue(e.compare(candidate, original, [0, 1], [[1, 2]])["identical"])
        for bad, span in (
            (original, [1, 2]),
            (bytes(96), [2, 3]),
            (candidate, [0, 2]),
            (candidate, [1, 4]),
        ):
            with self.assertRaises(ValueError):
                e.compare(bad, original, span, [[1, 2]])

    def test_x_is_not_missing_media(self):
        z = [
            {
                "code": "control",
                "obs": "X" * 9,
                "group": "unit",
                "component": "family",
                "hypothetical_component": "family",
            }
        ]
        tab = registry.visibility(z)
        self.assertEqual(tab["K"]["X"], 8)
        self.assertEqual(tab["fields"]["finish"]["X"], 1)
        for value in ("XXXXXX", "0XXXXXXXX", "ENANXXXXX", "123456789"):
            with self.assertRaises(ValueError):
                registry.visibility([{**z[0], "obs": value}])

    def test_minutes(self):
        self.assertEqual(plans.estimate(787340, 6), 1784808)
        self.assertEqual(plans.estimate(204140, 2), 604968)
        self.assertEqual(plans.estimate(0, 6, 3, 50, 0), 1080000)
        self.assertEqual(plans.estimate(522680, 4, 3, 50), 1624020)
        self.assertEqual(tables.stamp(119999, 0), "2:00")
        with self.assertRaises(ValueError):
            plans.estimate(6000, 6, -2, 20)

    def test_ring_independent_exhaustion(self):
        # Только длительности и два слоя, без содержания или меток.
        for n in (4, 5):
            data = tuple(
                (str(i), ms * 10, int(i < n))
                for i, ms in enumerate(
                    [150, 80, 40, 60, 54, 149, 24, 45, 92, 76][: n * 2]
                )
            )
            cycle = plans.ring(n, data, ("0", "1"))

            def objective(g, data=data, n=n):
                d = [sum(data[int(k)][1] for k in b) for b in g]
                a = [sum(data[int(k)][2] for k in b) for b in g]
                if not all(1 <= a[i] + a[i - 1] <= 3 for i in range(n)):
                    return (10**8, 0, 0)
                tot = [d[i] + d[i - 1] for i in range(n)]
                return (
                    max(tot),
                    max(tot) - min(tot),
                    sum(abs(a[i] + a[i - 1] - 2) for i in range(n)),
                )

            other = [t[0] for t in data[2:]]
            possible = (
                [("0", "1")] + [p[i : i + 2] for i in range(0, len(p), 2)]
                for p in itertools.permutations(other)
                if all(p[i] < p[i + 1] for i in range(0, len(p), 2))
            )
            self.assertEqual(objective(cycle), min(map(objective, possible)))
            self.assertEqual(set(itertools.chain(*cycle)), {r[0] for r in data})

    def test_csv_and_paths(self):
        for s in (" =1+1", "+123", "@abc", "\t-1"):
            with self.assertRaises(ValueError):
                package.as_csv({"headers": ["test"], "rows": [[s]]})
        with self.assertRaises(ValueError):
            check_zip.contents(package.compress({"../temp.json": b"{}"}))
        with self.assertRaises(ValueError):
            check_zip.contents(package.compress({"data/token.wav": b""}))
        with self.assertRaises(ValueError):
            check_zip.parse(b'{"x": 1,"x": 2}')

    @unittest.skipUnless(recount.PUBLIC.is_file(), "Сводка ещё не выпущена")
    def test_public_recount_and_mutation(self):
        pub = e.read(recount.PUBLIC)
        old = e.read(recount.PRIOR)
        self.assertEqual(recount.verify(pub, old)["plans"], 12)
        for col in ("forms", "other_forms", "team_audio_ms", "central_max_ms"):
            broken = copy.deepcopy(pub)
            broken["scenarios"]["v2-6x6"][col] += 1
            with self.assertRaises(ValueError):
                recount.verify(broken, old)
        broken = copy.deepcopy(pub)
        broken["observable"]["service"]["fields"]["finish"]["X"] = 1
        with self.assertRaises(ValueError):
            recount.verify(broken, old)
        for key in ("prior_sha256", "base", "rubric_sha256"):
            with self.assertRaises(ValueError):
                recount.verify({**pub, key: "0" * len(pub[key])}, old)
        with self.assertRaises(ValueError):
            recount.verify(pub, {**old, "unexpected": True})
        broken = copy.deepcopy(pub)
        broken["cz"]["historic"]["reserve"]["n"] += 1
        with self.assertRaises(ValueError):
            recount.verify(broken, old)
        # Общая сумма E прежняя, утрачен вклад калибровки в одном поле.
        broken = copy.deepcopy(pub)
        broken["scenarios"]["v2-5x6"]["other"]["fields"]["finish"] = 0
        with self.assertRaises(ValueError):
            recount.verify(broken, old)
        for key, lower, gap in (("v2-6x6", 1782980, 1828), ("v2-6x4", 1219296, 7920)):
            p = pub["scenarios"][key]
            self.assertEqual(p["central_total_ms"], p["people"] * lower)
            self.assertEqual(p["central_max_ms"], lower + gap)


class EmptyStores(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jsonschema as js

        cls.js = js
        cls.s = schema.schema()
        cls.validator = js.Draft202012Validator
        cls.validator.check_schema(cls.s)
        cls.defs = cls.s["$defs"]

    def ok(self, name, val):
        # Проверяем правила отдельных полей без создания прогнозов или бланков на контакты.
        return self.validator({"$defs": self.defs, "$ref": "#/$defs/" + name}).is_valid(
            val
        )

    def test_empty_and_no_mixing(self):
        for name, val in schema.files().items():
            self.assertEqual((Path(schema.__file__).parent / name).read_bytes(), val)
        for kind in schema.KINDS:
            empty = schema.empty(kind)
            schema.check(kind, empty)
            with self.assertRaises(ValueError):
                schema.check("primary" if kind != "primary" else "target", empty)
            with self.assertRaises(self.js.ValidationError):
                schema.check(kind, {**empty, "predictions": []})
        for key in ("primary", "target", "resolution"):
            props = set(schema.row_types()[key]["properties"])
            self.assertFalse(
                props
                & {
                    "prediction",
                    "model_spec",
                    "raw_prediction_sha256",
                    "fields",
                    "run_id",
                }
            )
            self.assertFalse(schema.row_types()[key]["additionalProperties"])
        self.assertNotIn(
            "primary_sha256", schema.row_types()["prediction"]["properties"]
        )

    def test_elapsed_timing_separate_store(self):
        # Только искусственные отметки часов, без участников, звонков и оценок.
        row = {
            "slot": "clock",
            "input_id": "fixture",
            "started_at": "2026-12-25T10:00:00Z",
            "stopped_at": "2026-12-25T10:00:06.001Z",
            "initial_ms": 1001,
            "replay_ms": 1000,
            "form_ms": 1000,
            "other_active_ms": 1000,
            "break_ms": 1000,
            "briefing_ms": 1000,
            "valid_first_pass": True,
        }

        def check(**changes):
            schema.check(
                "timing", {**schema.empty("timing"), "rows": [{**row, **changes}]}
            )

        check()
        for bad in (
            "mZ",
            "2026-02-29T00:00:00Z",
            "2026-12-25T10:00:00",
            "2026-12-25T10:00:00Z\n",
        ):
            with self.assertRaises(self.js.ValidationError):
                check(started_at=bad)
        for changes in (
            {"form_ms": 1001},
            {"initial_ms": 0, "other_active_ms": 2001},
            {"stopped_at": "2026-12-25T09:00:00Z"},
        ):
            with self.assertRaises(ValueError):
                check(**changes)
        # Отдельно можно сохранить сбой с неполным проходом.
        check(valid_first_pass=False, initial_ms=0)

    def test_na_nd_and_real_zero(self):
        self.assertTrue(
            self.ok("targetK", {"category": "0", "observed": True, "value": 0})
        )
        self.assertFalse(
            self.ok("targetK", {"category": "0", "observed": False, "value": None})
        )
        for flag in ("NA", "ND", "unresolved"):
            self.assertTrue(
                self.ok("targetK", {"category": flag, "observed": False, "value": None})
            )
            self.assertFalse(
                self.ok("targetK", {"category": flag, "observed": True, "value": 0})
            )
            self.assertFalse(
                self.ok("targetK", {"category": flag, "observed": False, "value": 0})
            )
        self.assertFalse(
            self.ok(
                "targetOutcome", {"category": "NA", "observed": False, "value": None}
            )
        )
        self.assertFalse(
            self.ok("targetOutcome", {"category": "O2", "observed": True, "value": 2})
        )
        self.assertTrue(
            self.ok(
                "targetOutcome", {"category": "O2", "observed": True, "value": "O2"}
            )
        )

    def test_field_reason_and_evidence(self):
        def field(val, a):
            return {"value": val, "note": "Проверка валидатора", "evidence_ms": a}

        for key, num in [("skill", "0"), ("outcome", "O6")]:
            self.assertTrue(self.ok(key, field(num, [0, 1])))
            self.assertFalse(self.ok(key, field(num, None)))
            self.assertFalse(self.ok(key, {**field(num, [0, 1]), "note": " "}))
            self.assertTrue(self.ok(key, field("ND", None)))
        self.assertFalse(self.ok("outcome", field("NA", None)))
        self.assertFalse(self.ok("skill", field("O2", [0, 1])))
        self.assertFalse(self.ok("skill", field("4", [0, 1])))

    def test_role_rule_and_empty_inputs(self):
        def skipped(v):
            return {"value": v, "note": "Контроль типа", "evidence_ms": None}

        r = {
            "role": "unclear",
            "skills": {k: skipped("ND") for k in schema.SKILLS},
            "outcome": skipped("ND"),
            "deal_evidence": "unavailable",
        }
        self.assertTrue(self.ok("response", r))
        r["skills"]["K1"] = skipped("NA")
        self.assertFalse(self.ok("response", r))
        for store in ("freeze", "primary", "prediction", "resolution", "target"):
            self.assertFalse(self.ok(store, {**schema.empty(store), "rows": [{}]}))


@unittest.skipUnless(
    (e.AREA / "evidence.json").is_file(),
    "Только для закрытой исследовательской среды v2",
)
class ActualVersion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = compute.collect()
        cls.main = cls.out["registry"]
        cls.index = {x["code"]: x for x in cls.main}
        cls.p = cls.out["plans"]
        cls.sets = registry.group_rows(cls.main, cls.p)
        cls.delivery, cls.report = package.delivery(cls.out)

    def test_denominators(self):
        self.assertEqual(len(self.main), 47)
        self.assertEqual(len(self.out["controls"]), 6)
        self.assertEqual(sum(r["muted_ms"] for r in self.main), 981060)
        self.assertEqual(sum(r["timing_ms"] for r in self.main), 3094120)
        self.assertEqual(sum(r["mask_count"] for r in self.main), 164)
        self.assertEqual(sum(r["parts"] for r in self.main), 57)
        self.assertEqual(
            self.index["T05"]["timing_policy"]["comment"], [[109700, 115100]]
        )
        self.assertEqual(
            [r["code"] for r in self.main if not r["timing_ms"]], ["T32", "T36", "T38"]
        )
        self.assertEqual(len({r["group"] for r in self.main}), 42)
        self.assertEqual(len(self.sets["core"]), 38)
        self.assertFalse(
            {r["code"] for r in self.sets["core"]}
            & {r["code"] for r in self.sets["reserve"]}
        )

    def test_technical_counts_and_invalid_subtraction(self):
        for group, counts in [
            ("contact", [8, 19, 20, 18, 9, 9, 20, 15, 14]),
            ("aspects", [8, 7, 16, 5, 1, 2, 16, 6, 5]),
            ("service", [0] * 9),
        ]:
            v = self.out["observable"][group]
            self.assertEqual([v["fields"][f]["E"] for f in check_zip.FIELDS], counts)
            self.assertEqual(sum(v["K"].values()), v["n"] * 8)
        g = copy.deepcopy(self.sets)
        g["service"][0]["obs"] = "X" * 8 + "P"
        with self.assertRaises(ValueError):
            registry.compare_baseline(
                g,
                e.read(e.NEW / "baseline.json"),
                e.read(e.NEW / "scenarios.json")["observations"],
            )

    def test_contact_families(self):
        self.assertEqual(self.index["T33"]["episode_order"], ["T35", "T34", "T33"])
        self.assertEqual(self.index["T39"]["episode_order"], ["T40", "T39"])
        self.assertEqual(self.index["T23"]["episode_order"], ["T24", "T23"])
        self.assertEqual(self.out["incremental"]["vs20"]["new_episodes"], 13)
        self.assertEqual(self.out["incremental"]["vs20"]["new_form_fields"], 6)
        self.assertEqual(self.out["extension"]["options"]["6"]["audio_ms"], 186830)
        self.assertEqual(self.out["extension"]["options"]["7"]["audio_ms"], 299450)
        self.assertTrue(all(not r["allowed_expert"] for r in self.main))
        self.assertEqual(
            {x["code"] for x in self.out["owner"] if x["when"] == "сейчас"},
            set(plans.CAL),
        )

    def test_still_protected(self):
        audio = self.out["listening"]
        self.assertEqual(len(audio["notes"]), 20)
        self.assertEqual(len(audio["receipts"]), 65)
        self.assertEqual(len(audio["from_v1"]), 46)
        self.assertEqual(len(audio["proposals"]), 21)
        self.assertTrue(
            all(
                x["delta_E"] is None and x["actual_change"] is None
                for x in audio["proposals"]
            )
        )
        self.assertTrue(all(q["flag"] for q in audio["from_v1"]))
        for ref in audio["controls"]:
            self.assertNotEqual(ref["focus"], ref["mask"])
            self.assertNotEqual(ref["mask"], ref["player"])
        a = {tuple(z["span"]): z for z in audio["measurements"]["T01"]}
        self.assertEqual(a[37800, 38800]["copy_nonzero"], 0)
        self.assertEqual(a[37800, 38800]["source_nonzero"], 15971)
        self.assertEqual(a[33430, 34980]["copy_nonzero"], 24792)
        self.assertEqual(a[35050, 43950]["copy_nonzero"], 0)
        self.assertEqual(a[43950, 46530]["copy_nonzero"], 41260)
        self.assertTrue(all(self.index[k]["copy_alert"] for k in plans.HOLD))

    def test_sh_identity_missing_media(self):
        item = e.read(e.NEST / "audit_inputs.json")["SH"][0]
        r = self.index["T00"]
        rec = e.read(e.v.PREV / "T00/record.json")
        for src, copy_row in [
            (dict(item, source_sha256="0" * 64), r),
            (item, dict(r, wav_sha256=None)),
        ]:
            with self.assertRaises(ValueError):
                e.verify_sh(copy_row, src, rec)
        with self.assertRaises(ValueError):
            e.verify_sh(r, item, {**rec, "masks": rec["masks"][:-1]})

    def test_catalogue_and_uncertain_media(self):
        items = self.out["catalogue"]
        self.assertEqual(len(items), 29)
        self.assertEqual(len({r["project"] for r in items}), 27)
        self.assertTrue(
            all(
                not x["audio_received"]
                and x["observable"] is None
                and x["expert_fit"] is None
                and x["publisher_http"] is None
                and "check" not in x
                for x in items
            )
        )
        self.assertEqual({r["id"] for r in items} & set(self.index), set())
        self.assertEqual(
            [r["id"] for r in items if r["same_project"]],
            ["CZ11", "CZ12", "CZ14", "CZ15"],
        )
        snapshot = e.read(e.NEST / "audit_inputs.json")
        for f, value in (
            ("audio_verified", True),
            ("duration_s", 0),
            ("topic", ""),
            ("project", ""),
            ("number", 8),
        ):
            cards = e.read(e.NEW / "CZ29.json")
            cards["cards"][0][f] = value
            with self.assertRaises(ValueError):
                e.catalogue(
                    snapshot,
                    cards,
                    e.read(e.OBS / "cz.json"),
                    e.read(e.CHECK / "cz_network.json"),
                )

    def test_schedules_drawn_by_technical_input_only(self):
        for p in self.p.values():
            check_zip.check_schedule(p, self.index)
            self.assertEqual(p["forms"] - p["other_forms"], 4)
        self.assertEqual(len(self.p), 19)
        self.assertEqual(self.p["v2-6x6"]["all"]["E"], 107)
        self.assertEqual(self.p["v2-6x6"]["other"]["E"], 93)
        self.assertEqual(self.p["v2-6x6"]["max_audio_ms"], 787340)
        self.assertEqual(self.p["v2-6x6"]["margin_ms"], 15192)
        self.assertEqual(self.p["v2-6x6"]["removed"], ["T39"])
        self.assertEqual(self.p["v2-6x6"]["added"], ["T25"])
        self.assertNotIn("T24", self.p["v2-6x6"]["ids"])
        self.assertEqual(self.p["no-later-contacts"]["only_contact"]["count"], 17)
        self.assertNotIn("T23", self.p["no-later-short"]["ids"])
        restricted = plans.narrow(
            [
                {**r, "outcome": object(), "rating": object(), "prediction": object()}
                for r in self.main
            ]
        )
        self.assertEqual(restricted, plans.narrow(self.main))
        for key in (
            "seller_id",
            "heard",
            "group_title",
            "prediction",
            "rating",
            "outcome",
            "url",
            "source_hypothesis",
        ):
            self.assertTrue(all(key not in row for row in restricted.values()))

    def test_no_doubling_or_substitution(self):
        for col, val in [
            ("forms", 40),
            ("other_forms", 36),
            ("rubric", "1.2"),
            ("qc", "unverified"),
            ("mode", "primary"),
            ("calibration", ["T01", "T01"]),
        ]:
            with self.assertRaises(ValueError):
                check_zip.check_schedule({**self.p["v2-6x6"], col: val}, self.index)
        for action in (
            "same_person",
            "same_call",
            "wrong_version",
            "seconds",
            "same_episode",
        ):
            p = copy.deepcopy(self.p["v2-6x6"])
            idx = copy.deepcopy(self.index)
            if action == "same_person":
                p["slots"][1]["slot"] = "E1"
            elif action == "same_call":
                p["slots"][1]["ids"][1] = "T00"
            elif action == "wrong_version":
                p["wav"]["T00"] = "1" * 64
            elif action == "seconds":
                p["slots"][0]["audio_ms"] += 10
            else:
                idx["T01"]["group"] = idx["T00"]["group"]
            with self.subTest(case=action), self.assertRaises(ValueError):
                check_zip.check_schedule(p, idx)

    def test_scenario_rejects_bad_source(self):
        for change in ("audio", "seller", "holds", "cal"):
            ext = e.read(e.NEW / "scenarios.json")
            s = ext["plans"][0]["slots"][0]
            if change == "audio":
                s["audio_cs"] += 1
            if change == "seller":
                s["sell"] += 1
            if change == "holds":
                s["ids"][2] = "T04"
            if change == "cal":
                s["ids"][0] = "T02"
            with self.subTest(case=change), self.assertRaises(ValueError):
                plans.scenario(self.main, ext)

    def test_summaries_do_not_export_closed_keys(self):
        pub = compute.aggregates(self.out)
        recount.verify(pub, e.read(recount.PRIOR))
        data = json.dumps(pub, ensure_ascii=False)
        self.assertNotRegex(
            data, r"\b(?:T\d\d|CZ\d\d)\b|https?://|candidate\.wav|\.flac|private/"
        )
        for r in self.main:
            for k in ("wav_sha256", "id", "group", "video", "heard", "loss"):
                self.assertNotIn(r[k], data)
        for k in (
            "records",
            "slots",
            "pairs",
            "check",
            "expert",
            "assignment",
            "prediction",
            "skills",
        ):
            self.assertNotIn(f'"{k}":', data)

    def test_archive_structure_and_damage(self):
        buf = self.delivery[check_zip.ARCHIVE]
        self.assertEqual(self.report["files"], 70)
        content = check_zip.contents(buf)
        self.assertFalse(
            any(
                s.endswith((".flac", ".wav", ".sqlite3", ".zip", ".mp3"))
                for s in content
            )
        )
        with self.assertRaises(ValueError):
            check_zip.contents(package.compress({**content, "SHA256SUMS.txt": b"0"}))
        # Даже корректная опись не разрешает включение аудио или форм.
        for key in (
            "method/primary.empty.json",
            "method/prediction.empty.json",
            "data/hidden.wav",
        ):
            damaged = {**content, key: b"{}"}
            damaged["SHA256SUMS.txt"] = package.sums(damaged)
            with self.assertRaises(ValueError):
                check_zip.verify(package.compress(damaged))
        self.assertEqual(check_zip.verify(buf), self.report)

    def test_optional_private_pair_check(self):
        raw = self.delivery[check_zip.ARCHIVE]
        matched = check_zip.compare_owner_pair(raw, e.PAIR.read_bytes())
        self.assertEqual(set(matched), {"T00", "T01"})
        self.assertEqual(sum(f["matched_windows"] for f in matched.values()), 12)
        with self.assertRaises(ValueError):
            check_zip.compare_owner_pair(raw, b"")

    def test_workbook_and_pdf(self):
        import fitz
        import openpyxl

        buf = self.delivery[check_zip.BOOK]
        wb = openpyxl.load_workbook(io.BytesIO(buf), data_only=True)
        self.assertEqual(len(wb.sheetnames), 20)
        self.assertEqual(wb["Матрица"].max_row, 51)
        self.assertEqual(wb["Опоры"].max_row, 427)
        self.assertEqual(wb["ЦЗ"].max_row, 33)
        self.assertEqual(wb["Калькулятор"]["H17"].value, 15.192)
        self.assertEqual(wb["Калькулятор"]["G24"].value, 20.4536)
        self.assertTrue(
            all(
                cell.hyperlink is None or cell.hyperlink.target is None
                for sheet in wb.worksheets
                for row in sheet
                for cell in row
            )
        )
        wb.close()
        with fitz.open(stream=self.delivery[check_zip.PDF], filetype="pdf") as book:
            self.assertEqual(len(book), 10)
            text = "\n".join(pg.get_text() for pg in book)
            self.assertTrue(
                all(
                    v in text
                    for v in ("29:45", "20:27", "T34", "T39", "T41", "12 проверок")
                )
            )
            self.assertNotIn("\ufffd", text)
            self.assertTrue(all(not pg.get_links() for pg in book))

    def test_repeatable(self):
        self.assertEqual(self.delivery, package.delivery(self.out)[0])
        prior = e.read(e.CHECK / "previous.json")
        self.assertTrue(all(e.checksum(e.ROOT / k) == h for k, h in prior.items()))
        self.assertEqual(e.checksum(e.OLD / "registry.json"), e.PINS["v1"])
        self.assertEqual(e.checksum(e.PAIR), e.PINS["pair"])


if __name__ == "__main__":
    unittest.main()
