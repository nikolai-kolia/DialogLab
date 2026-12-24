"""Проверка отбора двух копий без доступа к закрытым файлам."""

import io
import json
import sys
import tempfile
import unittest
import wave
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.intake.shevelev.owner import edge_pair as pair


class EdgePairTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(pair, "AREA", root / "выдача"))
        self.enterContext(patch.object(pair, "SOURCE", root / "вход"))
        self.dest = pair.AREA / "delivery" / pair.ARCHIVE
        delivery = pair.SOURCE / "delivery"
        delivery.mkdir(parents=True)
        results = pair.SOURCE / "results"
        (results / "summary").mkdir(parents=True)
        report = {"records": {}, "queue": []}
        index = {}
        self.wavs = {}
        with (
            zipfile.ZipFile(delivery / "Owner-Review.zip", "x") as kit,
            zipfile.ZipFile(delivery / "Owner-Audio.zip", "x") as audio,
        ):
            for n, code in enumerate(("T00", "T01", "T02")):
                data = io.BytesIO()
                end = 20 + n
                with wave.open(data, "wb") as w:
                    w.setparams((1, 2, 16000, 0, "NONE", ""))
                    w.writeframes(bytes(end * 32))
                wav = self.wavs[code] = data.getvalue()
                rec = {
                    "code": code,
                    "id": f"TECH-{n}",
                    "kind": "calls",
                    "group": "TECH",
                    "parent": pair.LOCK,
                    "version": "owner-derived-1",
                    "status": "pending",
                    "confirmations": [],
                    "released": False,
                    "masks": [[2, 4]],
                    "bounds": [[0, end]],
                    "wav_sha256": pair.digest(wav),
                    "sha": ["a" * 64],
                    "media": {"sha256": "b" * 64},
                    "turns": [{"text": "PRIVATE_STRING"}],
                }
                report["records"][code] = {
                    "id": rec["id"],
                    "wav": rec["wav_sha256"],
                    "flac": "b" * 64,
                    "end": end,
                }
                report["queue"].append({"code": code, "kind": "masks", "a": 2, "b": 4})
                record = json.dumps(rec).encode()
                folder = results / code
                folder.mkdir()
                (folder / "candidate.wav").write_bytes(wav)
                (folder / "record.json").write_bytes(record)
                done = {
                    "candidate.wav": pair.digest(wav),
                    "record.json": pair.digest(record),
                }
                (folder / "done.json").write_bytes(json.dumps(done).encode())
                index[code] = pair.sha(folder / "done.json")
                kit.writestr(f"Owner/records/{code}.json", record)
                audio.writestr(f"Owner/audio/{code}.wav", wav)
            html = f"const data = {json.dumps(report)};"
            (delivery / "Report.html").write_bytes(html.encode())
            kit.writestr("Owner/Report.html", html)
        self.index = results / "summary/records.json"
        self.index.write_bytes(json.dumps(index).encode())
        pins = {f.name: pair.sha(f) for f in [*delivery.iterdir(), self.index]}
        self.enterContext(patch.object(pair, "PINS", pins))
        self.folder = results / "T00"
        self.report = report
        self.record = json.loads((self.folder / "record.json").read_bytes())

    def test_exact_selection_and_checks(self):
        pair.run()
        original = self.dest.read_bytes()
        pair.run(check=True)
        pair.run()
        self.assertEqual(self.dest.read_bytes(), original)
        with zipfile.ZipFile(self.dest) as z:
            self.assertEqual(
                z.namelist(),
                ["MASKS.json", "SHA256SUMS.txt", "T00.wav", "T01.wav", "WINDOWS.txt"],
            )
            for code in ("T00", "T01"):
                self.assertEqual(z.read(code + ".wav"), self.wavs[code])
            for name in z.namelist():
                self.assertNotIn(b"PRIVATE_STRING", z.read(name))
            lines = z.read("SHA256SUMS.txt").decode().splitlines()
            self.assertEqual(len(lines), 4)
            for line in lines:
                checksum, name = line.split("  ")
                self.assertEqual(pair.digest(z.read(name)), checksum)
        self.assertFalse((pair.AREA / "work").exists())

    def test_no_replacement_or_auto_repair(self):
        with self.assertRaises(FileNotFoundError):
            pair.run(check=True)
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(b"keep")
        for check in (False, True):
            with self.assertRaises(ValueError):
                pair.run(check)
            self.assertEqual(self.dest.read_bytes(), b"keep")

    def test_tampering_blocks_build(self):
        for path in [
            self.index,
            self.folder / "record.json",
            self.folder / "candidate.wav",
            pair.SOURCE / "delivery/Report.html",
            pair.SOURCE / "delivery/Owner-Audio.zip",
        ]:
            raw = path.read_bytes()
            path.write_bytes(raw + b"!")
            with self.assertRaises(ValueError):
                pair.run()
            self.assertFalse(self.dest.exists())
            path.write_bytes(raw)

    def test_wrong_report_and_wrong_masks(self):
        for field, value in [
            ("wav_sha256", "0" * 64),
            ("masks", [[1, 4]]),
            ("released", True),
        ]:
            rec = json.dumps({**self.record, field: value}).encode()
            with self.assertRaises(ValueError):
                pair.check_record(
                    "T00", self.folder, self.report, rec, self.wavs["T00"]
                )

    def test_even_matching_hashes_require_valid_wav_and_masked_pcm(self):
        wav = self.wavs["T00"]
        for raw in [wav + b"x", wav[:108] + b"!" + wav[109:]]:
            (self.folder / "candidate.wav").write_bytes(raw)
            self.record["wav_sha256"] = self.report["records"]["T00"]["wav"] = (
                pair.digest(raw)
            )
            with self.assertRaises(ValueError):
                pair.check_record(
                    "T00",
                    self.folder,
                    self.report,
                    json.dumps(self.record).encode(),
                    raw,
                )
