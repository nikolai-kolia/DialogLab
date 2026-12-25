"""Отдельное хранилище заметок и времени. Сценарии на технической тишине."""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).parent))
from test_portal_flow import Visitor, study, technical_record, flask
from portal import workspace, store, stand
from research.annotation import calibration


def tools():
    return dict(
        section="K7",
        marks=[[200, 700]],
        position_ms=1010,
        selected=0,
        timing=dict(
            started_ms=1780000000000,
            stopped_ms=1780000012000,
            played=[[0, 8000]],
            paused=False,
            briefing=False,
            faults=[],
            initial_ms=8000,
            replay_ms=1000,
            form_ms=900,
            break_ms=100,
            other_active_ms=1000,
            briefing_ms=1000,
        ),
    )


class Timing(unittest.TestCase):
    def test_summary(self):
        obj = tools()
        workspace.validate(obj, 8000)
        row, notes = workspace.timing_row("A", "X", obj["timing"], 8000, True, [])
        self.assertEqual(notes, [])
        self.assertTrue(row["valid_first_pass"])
        calibration.timestamps(row)
        row["form_ms"] += 1
        with self.assertRaises(ValueError):
            calibration.timestamps(row)

    def test_invalid_states(self):
        obj = tools()
        for change in (
            {"marks": [[0, 8001]]},
            {"marks": [[3, 3]]},
            {"selected": True},
            {"selected": 1},
            {"section": "K10"},
            {"note": "нет"},
            {"position_ms": -1},
            {"timing": None},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                workspace.validate({**obj, **change}, 8000, obj)

    def test_timing_validation(self):
        for change in (
            {"stopped_ms": 0},
            {"form_ms": True},
            {"initial_ms": 8001},
            {"faults": ["text"]},
            {"played": [[0, 5000], [4200, 8000]]},
            {"played": [[0, 8001]]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                workspace.validate_timing({**tools()["timing"], **change}, 8000)

    def test_no_lost_counters(self):
        original = tools()
        for change in (dict(played=[[0, 7999]]), dict(form_ms=0, other_active_ms=1900)):
            v = deepcopy(original)
            v["timing"].update(change)
            with self.assertRaises(ValueError):
                workspace.validate(v, 8000, original)

    def test_invalid_pass_is_retained(self):
        for change in (
            dict(faults=["speed"]),
            dict(played=[[200, 8000]]),
            dict(briefing=True),
            dict(paused=True),
        ):
            v = tools()["timing"]
            v.update(change)
            r, issues = workspace.timing_row("A", "X", v, 8000, True, [])
            self.assertFalse(r["valid_first_pass"])
            self.assertTrue(issues)
            self.assertEqual(r["initial_ms"], 8000)

    def test_budget_stress_limit(self):
        plans = {
            "v2-6x6": dict(
                forms=36,
                max_slot_ms=787340,
                stress_max_ms=1976290,
                central_max_ms=1784808,
            ),
            "v2-6x4": dict(
                forms=24,
                max_slot_ms=522680,
                stress_max_ms=1368630,
                central_max_ms=1227216,
            ),
        }
        for per_form, decision in [
            (75000, "v2-6x6"),
            (120000, "v2-6x4"),
            (300000, "reduce_or_reschedule"),
        ]:
            p = dict(b_ms=120000, f_ms=per_form, r=0.2)
            result = calibration.project(plans, p)
            self.assertEqual(result["recommendation_only"], decision)
            self.assertFalse(result["assignment_created"])

    def test_gate_requires_paired_measurements(self):
        status = []
        rows = []
        for slot in ("timerA", "timerB"):
            for i, input_id in enumerate(("short", "long")):
                c = dict(slot=slot, input_id=input_id)
                status.append(
                    dict(
                        c,
                        active=True,
                        submitted=True,
                        issues=[],
                        duration_ms=8000,
                        assignment_sha256=str(i) * 64,
                    )
                )
                t = tools()["timing"]
                if i:
                    t["started_ms"] += 15000
                    t["stopped_ms"] += 14000
                    t["briefing_ms"] = 0
                rows.append(workspace.timing_row(slot, input_id, t, 8000, True, [])[0])
        self.assertEqual(
            calibration.parameters(rows, status, [8000, 8000]),
            dict(f_ms=1900, r=0.125, b_ms=1000),
        )
        for bad in (
            rows[:3],
            rows[:3] + [rows[0]],
            rows[:3] + [dict(rows[3], valid_first_pass=False)],
        ):
            with self.assertRaises(ValueError):
                calibration.parameters(bad, status, [8000, 8000])
        status[1]["assignment_sha256"] = "f" * 64
        with self.assertRaises(ValueError):
            calibration.parameters(rows, status, [8000, 8000])

    def test_timing_export_isolation(self):
        import hashlib

        def empty_export(fixture, extra=False, mismatched=False):
            # Пустые таблицы для проверки формата. Без оценок и замеров людей.
            dst = BytesIO()
            table = dict(schema_version="S2-blind-comparison-1", kind="timing", rows=[])
            status = dict(schema="portal-time-1", technical_fixture=fixture, records=[])
            files = {
                "timing.json": table,
                "fixture-timing.json": table,
                "status.json": status,
            }
            hashes = []
            with ZipFile(dst, "w") as archive:
                for name, obj in files.items():
                    raw = json.dumps(obj).encode()
                    hashes.append(hashlib.sha256(raw).hexdigest() + "  " + name)
                    archive.writestr(name, raw)
                if extra:
                    archive.writestr("not-allowed.txt", b"")
                if mismatched:
                    hashes[0] = hashes[1]
                archive.writestr("SHA256SUMS.txt", "\n".join(hashes))
            dst.seek(0)
            return dst

        self.assertEqual(calibration.timing_only(empty_export(False)), ([], []))
        for archive in [
            empty_export(True),
            empty_export(False, extra=True),
            empty_export(False, mismatched=True),
        ]:
            with self.assertRaises(ValueError):
                calibration.timing_only(archive)
        with self.assertRaises(ValueError):
            calibration.evaluate(empty_export(False))
        with self.assertRaises(ValueError):
            calibration.unique_fields([("x", True), ("x", False)])

    def test_budget_from_study_snapshot(self):
        plans = json.loads(calibration.DEFAULT.read_bytes())["plans"]
        baseline = dict(b_ms=120000, f_ms=120000, r=0.2)
        report = calibration.project(plans, baseline)
        for name, row in report["plans"].items():
            self.assertEqual(row["max_ms"], plans[name]["central_max_ms"])
            self.assertEqual(
                row["max_with_long_repeat_ms"], plans[name]["stress_max_ms"]
            )
        self.assertEqual(report["recommendation_only"], "v2-6x4")
        # Чувствительность расчёта без измерений людей.
        fast = dict(b_ms=30000, f_ms=30000, r=0.1)
        self.assertEqual(
            calibration.project(plans, fast)["recommendation_only"], "v2-6x6"
        )
        self.assertEqual(
            calibration.project(plans, fast, 1500000)["recommendation_only"], "v2-6x4"
        )
        reserve = calibration.project(plans, baseline, backup=True)
        self.assertEqual(set(reserve["plans"]), {"without-T01"})
        self.assertFalse(reserve["assignment_created"])

    def test_stand_require_explicit_local(self):
        from unittest.mock import patch

        with patch.dict(
            "os.environ",
            {
                "PORTAL_FIXTURE": "0",
                "PORTAL_SITE": stand.SITE,
                "PORTAL_ORIGIN": stand.ORIGIN,
            },
        ):
            with self.assertRaises(ValueError):
                stand.local()


@unittest.skipUnless(flask, "Установите зависимости портала")
class Storage(unittest.TestCase):
    def test_private_drafts_and_export(self):
        with study() as s:
            path = "/api/tasks/" + s.call_id
            u, v = Visitor(s.origin), Visitor(s.origin)
            for person, code in [(u, "E01"), (v, "E02")]:
                person.login(s.register(code))
                s.assign(code)
            req = dict(workspace=tools(), revision=0, record=technical_record("E01"))
            self.assertEqual(
                u.request(
                    path + "/draft", dict(req, workspace={"anything": True})
                ).status,
                400,
            )
            self.assertIsNone(u.ok(path).json()["workspace"])
            u.ok(path + "/draft", req)
            self.assertEqual(u.request(path + "/draft", req).status, 409)
            self.assertIsNone(v.ok(path).json()["workspace"])
            self.assertEqual(u.ok(path).json()["workspace"], tools())
            self.assertEqual(v.request("/api/admin/timing").status, 403)
            telemetry = s.admin.ok("/api/admin/timing")
            with ZipFile(BytesIO(telemetry.body)) as z:
                self.assertEqual(json.loads(z.read("timing.json"))["rows"], [])
                self.assertFalse(
                    json.loads(z.read("fixture-timing.json"))["rows"][0][
                        "valid_first_pass"
                    ]
                )
                self.assertNotIn(b"skills", z.read("status.json"))
                self.assertNotIn(b"marks", z.read("status.json"))
            file = s.folder / "only-time.zip"
            file.write_bytes(telemetry.body)
            with self.assertRaisesRegex(ValueError, "Учебный"):
                calibration.timing_only(file)
            u.ok(path + "/final", dict(req, revision=1))
            self.assertEqual(
                u.request(path + "/draft", dict(req, revision=2)).status, 409
            )
            self.assertFalse(
                s.admin.ok("/api/admin/cases/" + s.call_id).json()["ready"]
            )
            self.assertEqual(
                s.admin.ok("/api/admin").json()["calls"][0]["locked"], False
            )
            with store.transaction(store.Settings.load(), False) as db:
                raw = db.execute("SELECT form FROM primary_forms").fetchone()[0]
                self.assertNotIn(b"timing", raw)
                self.assertNotIn(b"marks", raw)

    def test_old_client_after_timed_draft(self):
        with study() as s:
            path = "/api/tasks/" + s.call_id
            person = Visitor(s.origin)
            person.login(s.register("E01"))
            s.assign("E01")
            record = technical_record("E01")
            person.ok(
                path + "/draft", dict(workspace=tools(), record=record, revision=0)
            )
            person.ok(path + "/final", dict(record=record, revision=1))
            with ZipFile(BytesIO(s.admin.ok("/api/admin/timing").body)) as z:
                self.assertIn(
                    "disabled",
                    json.loads(z.read("status.json"))["records"][0]["issues"],
                )
