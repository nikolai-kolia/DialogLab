"""Изолированное рабочее место владельца на технических репликах без звука."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "intake/shevelev/owner"))
import owner_qc as owner


class OwnerDrafts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.work = self.base / "work"
        self.path = self.work / "revisions.sqlite3"
        self.source = {
            "id": "TECH",
            "group": "G",
            "context": False,
            "sha256": "a" * 64,
            "analysis_sha256": "b" * 64,
            "parts": [
                {
                    "number": 1,
                    "start": 0,
                    "end": 500,
                    "clusters": {"auto": [], "two": []},
                }
            ],
        }
        line = {
            "start": 1,
            "end": 499,
            "text": "[TECH]",
            "role": "unknown",
            "flags": ["pii"],
        }
        part = {
            "number": 1,
            "mode": "auto",
            "cluster_roles": {"auto": {}, "two": {}},
            "turns": [line],
        }
        self.record = {
            "code": "T99",
            "id": self.source["id"],
            "sha": [self.source["sha256"]],
            "oldsha": self.source["analysis_sha256"],
            "turns": [dict(line, part=1, n=0, flags=["masked", "pii"])],
            "qc": [part],
        }

    def items(self, record=None):
        return owner.drafts({"T99": record or self.record}, {"TECH": self.source})

    def test_index_and_code_binding(self):
        path = self.base / "records/T99.json"
        path.parent.mkdir()
        path.write_text(json.dumps(self.record))
        files = {"records/T99.json": sha256(path.read_bytes()).hexdigest()}
        manifest = {
            "format": "owner-1",
            "lock": owner.LOCK,
            "files": files,
            "release": owner.digest(files),
        }
        index = self.base / "manifest.json"
        index.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            owner.read_records(self.base)
        with patch.object(owner, "CODE_MAP", owner.digest({"T99": "TECH"})):
            self.assertEqual(owner.read_records(self.base), {"T99": self.record})
            for field in ("lock", "release"):
                index.write_text(json.dumps({**manifest, field: "0" * 64}))
                with self.assertRaises(ValueError):
                    owner.read_records(self.base)
            index.write_text(json.dumps(manifest))
            path.write_text("{}")
            with self.assertRaises(ValueError):
                owner.read_records(self.base)

    def test_draft_links_and_boundaries(self):
        for change in (
            {"sha": ["9" * 64]},
            {"oldsha": "8" * 64},
            {"id": "OTHER"},
            {"status": "expert"},
            {"confirmations": ["roles"]},
            {"released": True},
            {"parent": "0" * 64},
            {"turns": [dict(self.record["turns"][0], part=2)]},
            {"turns": [dict(self.record["turns"][0], text="[OTHER]")]},
            {"turns": [dict(self.record["turns"][0], flags=[])]},
        ):
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                self.items({**self.record, **change})
        bad = deepcopy(self.record)
        bad["qc"][0]["turns"][0]["end"] = bad["turns"][0]["end"] = 501
        with self.assertRaises(ValueError):
            self.items(bad)
        self.assertFalse(self.work.exists())

    def test_dry_run_resume_and_protection(self):
        items = self.items()
        owner.install(self.work, items, check_only=True)
        self.assertFalse(self.work.exists())
        owner.install(self.work, items)
        store = owner.server.Store(self.path)
        draft = store.read(self.source, [])
        self.assertEqual(draft["parts"], self.record["qc"])
        self.assertEqual(draft["revision"], 1)
        self.assertEqual(draft["events"], [])
        self.assertIsNone(
            owner.server.make_export(self.source, draft)["expert_clearance"]
        )
        draft["parts"][0]["turns"][0]["text"] = "[EDIT]"
        store.save(
            self.source,
            {
                "analysis_sha256": self.source["analysis_sha256"],
                "revision": 1,
                "parts": draft["parts"],
            },
        )
        before = self.path.read_bytes()
        with self.assertRaises(owner.InstallError):
            owner.install(self.work, items)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(store.read(self.source, [])["revision"], 2)

    def test_failure_does_not_publish_partial_database(self):
        items = self.items()
        with (
            patch.object(owner.server, "validate_export", side_effect=InterruptedError),
            self.assertRaises(InterruptedError),
        ):
            owner.install(self.work, items)
        self.assertFalse(self.path.exists())
        store = owner.server.Store(self.path)
        (self.work / "evidence").mkdir()
        owner.install(self.work, items)
        self.assertEqual(store.read(self.source, [])["revision"], 1)

    def test_same_revision_created_while_staging(self):
        items = self.items()
        store = owner.server.Store(self.path)
        validate = owner.server.validate_export

        def concurrent_save(export, source):
            validate(export, source)
            parts = deepcopy(self.record["qc"])
            parts[0]["turns"][0]["text"] = "[FIRST]"
            store.save(
                source,
                {
                    "analysis_sha256": source["analysis_sha256"],
                    "revision": 0,
                    "parts": parts,
                },
            )

        with (
            patch.object(owner.server, "validate_export", side_effect=concurrent_save),
            self.assertRaises(owner.InstallError),
        ):
            owner.install(self.work, items)
        row = store.read(self.source, [])
        self.assertEqual(row["revision"], 1)
        self.assertEqual(row["parts"][0]["turns"][0]["text"], "[FIRST]")

    def test_existing_evidence_is_protected_before_import(self):
        evidence = self.work / "evidence"
        evidence.mkdir(parents=True)
        proof = evidence / "existing.txt"
        proof.write_bytes(b"TECH")
        with self.assertRaises(owner.InstallError):
            owner.install(self.work, self.items())
        self.assertFalse(self.path.exists())
        self.assertEqual(proof.read_bytes(), b"TECH")


def check_package(package, wine=None):
    """Только явный запуск на закрытой копии. Рабочие базы и сеть не нужны."""
    root = Path(__file__).resolve().parents[2]
    kit = root / "private/S2-QC-delivery"
    runtime = kit / "DialogLab_QC_Windows_x64.zip"
    payload = kit / "DialogLab_QC_Private.zip"
    owner.require(
        owner.sha(runtime)
        == "03a6074c14ecc1dd6265bc6c520e03ac5727c2f1b177a8a3ea4cd1ee68153a2e",
        "Неизвестный дистрибутив Windows QC",
    )
    # Не смешиваем тестовую SQLite со сканируемыми возвратами в private.
    with tempfile.TemporaryDirectory(prefix="dialoglab-owner-qc-") as td:
        base = Path(td)
        with ZipFile(runtime) as z:
            z.extractall(base)
        config = json.loads((base / "transfer.json").read_bytes())
        owner.require(owner.sha(payload) == config["private_sha256"], "Версия S2-QC")
        with ZipFile(payload) as z:
            z.extractall(base)
        batch = Path("data/raw/shevelev") / config["batch"]
        for sub in ("calls", "context"):
            shutil.copytree(root / batch / sub, base / batch / sub)
        with ZipFile(package) as z:
            for name in z.namelist():
                if name.startswith("Owner/") or name == "OwnerQC.bat":
                    z.extract(name, base)
        script = Path(owner.__file__).resolve()
        for source, target in (
            (script, base / "Owner/owner_qc.py"),
            (script.with_name("OwnerQC.bat"), base / "OwnerQC.bat"),
        ):
            owner.require(
                source.read_text(encoding="utf-8")
                == target.read_text(encoding="utf-8"),
                "Проверьте версию запуска Owner",
            )
        runtime_cmd = [str(wine), r"runtime\python.exe"] if wine else [sys.executable]

        def run(*args, expected=0):
            p = subprocess.run(
                [*runtime_cmd, "-I", "-B", "-X", "utf8", *args],
                cwd=base,
                capture_output=True,
                check=False,
                timeout=90,
            )
            owner.require(p.returncode == expected, "Ошибка проверки " + args[0])

        db = base / "work/revisions.sqlite3"
        run("Owner/owner_qc.py", "--check")
        owner.require(not db.exists(), "Запись при предварительной проверке")
        run("Owner/owner_qc.py")
        initial = owner.sha(db)
        run("Owner/owner_qc.py", expected=1)
        owner.require(owner.sha(db) == initial, "Изменение базы при повторе")
        run("workstation.py", "return")
        (archive,) = (base / "work/return").glob("*.zip")
        run("workstation.py", "verify", "work/return/" + archive.name)
        records = owner.read_records(base / "Owner")
        with ZipFile(archive) as z:
            owner.require(len(z.namelist()) == 48, "Состав возврата")
            for r in records.values():
                item = json.loads(z.read(r["id"] + ".json"))
                owner.require(
                    item["base_revision"] == 1
                    and item["parts"] == r["qc"]
                    and item["qc_state"] == "pending"
                    and not item["events"]
                    and item["expert_clearance"] is None,
                    "Несовпадение черновика после возврата",
                )
        # Наличие черновика не должно открывать выпуск, даже для приоритетных ID.
        sys.path.insert(0, str(root / "research/annotation"))
        from portal import transfer

        output = base / "denied.zip"
        for code in ("T00", "T01"):
            try:
                transfer.prepare(
                    base, records[code]["id"], base / "no-permit.json", output
                )
            except ValueError as err:
                owner.require(
                    str(err) == "Отсутствует финальный допуск QC", "Причина отказа"
                )
            else:
                raise owner.InstallError("Передача без допуска")
        owner.require(
            not output.exists() and initial == owner.sha(db), "Изменилась база QC"
        )
        print("Проверены 47 черновиков, отказ при повторе и возврат. Подтверждений 0.")
        print("Без допуска QC оба пилота отклонены. Выпусков для портала 0.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=check_package.__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--wine", type=Path)
    args = parser.parse_args()
    check_package(args.package, args.wine)
