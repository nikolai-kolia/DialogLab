"""Отзыв, срок допуска и восстановление закрытой технической установки."""

from contextlib import closing
import json
import os
import sqlite3
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_portal_flow import Visitor, flask, portal_cli, study, technical_record


@unittest.skipIf(flask is None, "нужны зависимости экспертного портала")
class Access(unittest.TestCase):
    def test_expiry_and_reissue_on_open_session(self):
        from portal import store

        with study() as s:
            e = Visitor(s.origin)
            code = s.register("E01")
            e.login(code)
            self.assertEqual(
                Visitor(s.origin).request("/api/login", {"code": code}).status, 401
            )
            s.assign("E01")
            route = "/audio/" + s.call_id
            self.assertEqual(e.ok(route, headers={"Range": "bytes=0-43"}).status, 206)
            new = s.admin.ok("/api/admin/invite", {"expert": "E01"}).json()["invite"]
            self.assertEqual(e.request(route).status, 401)
            e.login(new)
            with store.transaction(store.Settings.load()) as db:
                db.execute("UPDATE grants SET expires=0 WHERE expert='E01'")
            self.assertEqual(e.ok("/api/tasks").json()["tasks"], [])
            self.assertEqual(
                e.request(route, headers={"Range": "bytes=44-87"}).status, 404
            )
            self.assertEqual(
                e.request(
                    "/api/tasks/" + s.call_id + "/draft",
                    {"revision": 0, "record": technical_record("E01")},
                ).status,
                404,
            )

    def test_backup_restore_and_incomplete_blind_panel(self):
        from portal import store

        with study() as s:
            e = Visitor(s.origin)
            e.login(s.register("E01"))
            s.assign("E01")
            e.ok(
                "/api/tasks/" + s.call_id + "/final",
                {"revision": 0, "record": technical_record("E01")},
            )
            before = s.folder / "before.zip"
            copy = s.folder / "copy.zip"
            recovered = s.folder / "restored"
            portal_cli("export", before)
            with ZipFile(before) as exported:
                self.assertFalse(any("/primary/" in n for n in exported.namelist()))
            with store.transaction(store.Settings.load()) as db:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("DELETE FROM primary_forms")
                expected = bytes(
                    db.execute("SELECT form FROM primary_forms").fetchone()[0]
                )
            digest = portal_cli("backup", copy)
            self.assertEqual(len(digest), 64)
            with patch.dict(os.environ, PORTAL_HOME=str(recovered)):
                portal_cli("restore", copy)
                with self.assertRaises(RuntimeError):
                    portal_cli("restore", copy)
                with closing(sqlite3.connect(recovered / "portal.sqlite3")) as db:
                    self.assertEqual(
                        db.execute("SELECT sum(active) FROM people").fetchone()[0], 0
                    )
                    self.assertEqual(
                        db.execute("SELECT count(*) FROM sessions").fetchone()[0], 0
                    )
                    self.assertEqual(
                        db.execute("SELECT sum(enabled) FROM calls").fetchone()[0], 0
                    )
                    self.assertEqual(
                        db.execute("SELECT count(*) FROM invites").fetchone()[0], 0
                    )
                portal_cli("close-study")
                with self.assertRaises(RuntimeError):
                    portal_cli("coordinator", "--code", "CO01")
                after = s.folder / "after.zip"
                portal_cli("export", after)
                with ZipFile(after) as z:
                    self.assertEqual(
                        z.read(f"calls/{s.call_id}/primary/E01.json"), expected
                    )
                    self.assertFalse(z.read("fixture.jsonl") or z.read("ml.jsonl"))
                    self.assertFalse(
                        json.loads(z.read("index.json"))["calls"][0]["ready"]
                    )
