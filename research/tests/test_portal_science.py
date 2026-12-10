"""Проверки правил на технических строках. Данные не используются для исследования."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "annotation"))
from portal import science
import merge_reviews

AT = "2026-12-10T09:00:00+00:00"
CALL = {
    "alias": "F1",
    "group_alias": "GROUP",
    "contact": 1,
    "duration": 4.0,
    "source": "fixture",
    "manifest_sha256": "a" * 64,
    "media_sha256": "b" * 64,
    "analysis_sha256": "c" * 64,
    "qc_revision": 1,
}


def item(value):
    measured = value not in ("NA", "ND", "")
    return {
        "value": value,
        "start": "0" if measured else "",
        "end": "1" if measured else "",
        "note": "Техническая проверка",
    }


def entry(value="2", outcome="O1"):
    return {
        "role": "first",
        "skills": {k: item(value) for k in science.SKILLS},
        "outcome": item(outcome),
        "deal_evidence": "unavailable",
    }


def form(call, expert, value="2", outcome="O1"):
    return json.loads(
        science.final_form(science.package(call, expert), entry(value, outcome), AT)
    )


class ScientificContract(unittest.TestCase):
    def test_existing_protocol_accepts_each_primary_and_pair(self):
        packages = [science.package(CALL, e) for e in ("E01", "E02")]
        forms = [
            science.final_form(packages[0], entry(), AT),
            science.final_form(packages[1], entry("3", "O4"), AT),
        ]
        result = merge_reviews.comparison(packages, forms)
        self.assertEqual(len(result["category_disagreements"]["F1"]), 9)
        c = science.comparison([json.loads(f) for f in forms])
        self.assertEqual(c["differences"], list(science.SKILLS) + ["outcome"])
        self.assertEqual(c["form_sha256"]["E01"], hashlib.sha256(forms[0]).hexdigest())
        self.assertEqual(c["fields"]["outcome"]["evidence"]["E01"]["start"], "0")

    def test_draft_and_final_have_different_validation(self):
        pkg = science.package(CALL, "E01")
        record = entry()
        record["skills"]["K1"]["end"] = ""
        science.validate_draft(pkg, record)
        with self.assertRaises(ValueError):
            science.final_form(pkg, record, AT)
        record["skills"]["K1"] = item("")
        record["skills"]["K1"]["note"] = ""
        science.validate_draft(pkg, record)
        with self.assertRaises(ValueError):
            science.final_form(pkg, record, AT)
        for val in ("nan", "inf", "8"):
            record["skills"]["K1"] = dict(item("0"), end=val)
            with self.assertRaises(ValueError):
                science.final_form(pkg, record, AT)
        record = entry()
        record["role"] = "unclear"
        with self.assertRaises(ValueError):
            science.final_form(pkg, record, AT)

    def test_distinct_compatible_experts(self):
        a, b = form(CALL, "E01"), form(CALL, "E02")
        for pair in (
            [a],
            [a, a],
            [a, form(dict(CALL, qc_revision=2), "E02")],
            [a, {**b, "status": "draft"}],
        ):
            with self.assertRaises(ValueError):
                science.comparison(pair)

    def test_adjudication_preserves_evidence_and_masks(self):
        a, b = form(CALL, "E01"), form(CALL, "E02", "NA", "ND")
        original = deepcopy([a, b])
        values = dict(role="first", outcome="O1", **dict.fromkeys(science.SKILLS, "2"))
        values.update(K1="NA", K2="ND", K3="unresolved", K4="0")
        with self.assertRaises(ValueError):
            science.decide(
                [a, b], values, "Техническое решение", "A01", "arbitration", AT
            )
        rationale = {
            "note": "Техническое решение",
            "evidence": {"K4": {"start": "1", "end": "2"}},
        }
        decision = science.decide(
            [a, b], values, rationale, "A01", "arbitration", AT, duration=4
        )
        self.assertEqual([a, b], original)
        self.assertEqual(
            decision["intervals"]["K4"], [{"decision": True, "start": "1", "end": "2"}]
        )
        self.assertEqual(decision["intervals"]["outcome"][0]["expert"], "E01")
        row = science.ml_row(
            dict(
                CALL,
                call_id="TECH1",
                case_group="TECHGROUP",
                assignment_sha256=a["assignment_sha256"],
            ),
            decision,
        )
        self.assertEqual(row["targets"]["K4"], 0)
        self.assertTrue(row["observed"]["K4"])
        self.assertTrue(row["technical_fixture"])
        for k in ("K1", "K2", "K3"):
            self.assertIsNone(row["targets"][k])
            self.assertFalse(row["observed"][k])
        self.assertEqual(row["targets"]["outcome"], "O1")
        self.assertEqual(row["case_group"], "TECHGROUP")
        with self.assertRaises(ValueError):
            science.ml_row(dict(CALL, media_sha256="changed"), decision)
        with self.assertRaises(ValueError):
            science.ml_row(dict(CALL, assignment_sha256="changed"), decision)
        with self.assertRaises(ValueError):
            science.decide(
                [a, b], values, rationale, "E01", "arbitration", AT, duration=4
            )
        with self.assertRaises(ValueError):
            science.decide(
                [a, b], values, rationale, "A01", "arbitration", AT, duration=1
            )

    def test_consensus_and_unresolved_role(self):
        a, b = form(CALL, "E01"), form(CALL, "E02")
        v = dict(role="first", outcome="O1", **dict.fromkeys(science.SKILLS, "2"))
        self.assertEqual(
            science.decide([a, b], v, "Протокол", "C01", "consensus", AT)["values"], v
        )
        with self.assertRaises(ValueError):
            science.decide([a, b], dict(v, K1="NA"), "Протокол", "C01", "consensus", AT)
        with self.assertRaises(ValueError):
            science.decide(
                [a, b], dict(v, role="unresolved"), "Протокол", "A01", "arbitration", AT
            )

    def test_pairwise_agreement_three_experts_and_missingness(self):
        cases = []
        for n, (left, right, lo, ro) in enumerate(
            [
                ("0", "0", "O1", "O1"),
                ("1", "2", "O1", "O2"),
                ("3", "3", "O2", "O2"),
                ("NA", "ND", "ND", "O1"),
            ]
        ):
            call = dict(CALL, alias="F" + str(n))
            forms = [form(call, "E01", left, lo), form(call, "E02", right, ro)]
            if n == 0:
                forms.append(form(call, "E03", "NA", "ND"))
            cases.append(forms)
        groups = {f"F{i}": "G" + str(i) for i in range(4)}
        result = science.agreement(cases, groups)["strata"][0]
        self.assertEqual(len(result["pairs"]), 3)
        pair = result["pairs"][0]
        k = pair["fields"]["K1"]
        self.assertEqual(k["contacts"], 4)
        self.assertEqual(k["eligible_case_groups"], 3)
        self.assertAlmostEqual(k["mae"], 1 / 3)
        self.assertAlmostEqual(k["exact"], 2 / 3)
        self.assertAlmostEqual(k["kappa"], 1 - 3 / 13)
        self.assertEqual(k["absolute_distance_counts"]["1"], 1)
        self.assertIn({"left": "NA", "right": "ND", "n": 1}, k["table"])
        o = pair["fields"]["outcome"]
        self.assertAlmostEqual(o["kappa"], 0.4)
        self.assertNotIn("mae", o)
        self.assertEqual(
            result["pairs"][1]["fields"]["K1"]["reason"], "no_comparable_contacts"
        )
        with self.assertRaises(ValueError):
            science.agreement(cases + cases[:1], groups)

    def test_degenerate_distributions(self):
        for pairs, groups, reason in [
            ([("3", "3")], ["A"], "fewer_than_two_contacts"),
            ([("3", "3"), ("3", "3")], ["A", "B"], "zero_expected_disagreement"),
            ([("0", "3"), ("2", "2")], ["A", "A"], "single_case_group"),
        ]:
            info = science.pair_metric(pairs, True, groups)
            self.assertIsNone(info["kappa"])
            self.assertEqual(info["reason"], reason)
        self.assertEqual(science.agreement([])["strata"], [])


if __name__ == "__main__":
    unittest.main()
