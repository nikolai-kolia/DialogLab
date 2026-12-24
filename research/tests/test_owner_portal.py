"""Контроль двух закрытых выгрузок на одной штатной фикстуре без речи."""

import json
import unittest
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from test_portal_flow import Visitor, flask, study, technical_record


@unittest.skipUnless(flask, "Нужны зависимости экспертного портала")
class OwnerPortal(unittest.TestCase):
    def test_fixture_refused_by_empty_research_instance(self):
        from portal import store

        with study() as s:
            release = s.folder / "release.zip"
            digest = sha256(release.read_bytes()).hexdigest()
            local = store.Settings.load()
            self.assertEqual(store.import_release(local, release, digest), s.call_id)
            empty = store.initialize(
                replace(local, home=s.folder / "empty", fixture=False)
            )
            with self.assertRaisesRegex(store.Problem, "Режим исследования"):
                store.import_release(empty, release, digest)
            with store.transaction(empty) as db:
                count = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
                self.assertEqual(count, 0)
            self.assertFalse(list((empty.home / "media").iterdir()))

    def export(self, admin):
        with ZipFile(BytesIO(admin.ok("/api/admin/export").body)) as z:
            files = {name: z.read(name) for name in z.namelist()}
        index = json.loads(files.pop("index.json"))
        self.assertEqual(
            index["files"], {k: sha256(v).hexdigest() for k, v in files.items()}
        )
        self.assertEqual(files["ml.jsonl"], b"")
        return files

    def test_arbitration_preserves_blind_forms_and_agreement(self):
        with study() as s:
            prefix = f"calls/{s.call_id}/"
            route = f"/api/admin/cases/{s.call_id}/decision"
            experts = ("E01", "E02")
            visitors = {}
            for expert in experts:
                visitors[expert] = Visitor(s.origin)
                visitors[expert].login(s.register(expert))
                s.assign(expert)
            for expert, visitor in visitors.items():
                visitor.ok(
                    f"/api/tasks/{s.call_id}/final",
                    {"revision": 0, "record": technical_record(expert)},
                )
            before = self.export(s.admin)
            self.assertEqual(before["fixture.jsonl"], b"")
            self.assertNotIn(prefix + "decision.json", before)
            strata = json.loads(before["agreement.json"])["strata"]
            self.assertEqual([row["source"] for row in strata], ["fixture"])
            fields = strata[0]["pairs"][0]["fields"]
            self.assertEqual(fields["K1"]["mae"], 2)
            self.assertEqual(fields["K1"]["reason"], "fewer_than_two_contacts")
            self.assertIsNone(fields["outcome"]["kappa"])
            self.assertNotIn("mae", fields["outcome"])

            values = {f"K{i}": "2" for i in range(1, 7)}
            values.update(role="first", K7="NA", K8="ND", outcome="O2")
            rationale = {"note": "Тест нового интервала K1", "evidence": {}}
            payload = {
                "method": "arbitration",
                "values": values,
                "rationale": rationale,
            }
            self.assertEqual(s.admin.request(route, payload).status, 400)
            rationale["evidence"]["K1"] = {"start": "2", "end": "3"}
            s.admin.ok(route, payload)
            self.assertEqual(s.admin.request(route, payload).status, 409)

            after = self.export(s.admin)
            for name in before.keys() - {"fixture.jsonl"}:
                self.assertEqual(before[name], after[name], name)
            decision = after[prefix + "decision.json"]
            self.assertEqual(
                json.loads(decision)["form_sha256"],
                {
                    e: sha256(before[prefix + f"primary/{e}.json"]).hexdigest()
                    for e in experts
                },
            )
            target = json.loads(after["fixture.jsonl"])
            self.assertTrue(target["technical_fixture"])
            self.assertEqual(target["decision_sha256"], sha256(decision).hexdigest())
            self.assertEqual(target["targets"]["K1"], 2)
            self.assertEqual(target["targets"]["outcome"], "O2")
            self.assertEqual(target["deal_evidence"], "unavailable")
