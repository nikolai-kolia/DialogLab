"""Автономная сборка на временных WAV тишины без закрытой поставки и Windows."""

import hashlib
import io
import json
import sys
import tempfile
import unittest
import wave
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.intake.shevelev.owner import join_parts as kit


class OwnerPartsTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.work = root / "Проверка сборки"
        self.work.mkdir()
        self.paths = [root / "Owner-02.zip", self.work / "Owner-03.zip"]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(bytes(32))
        self.wav = buf.getvalue()
        self.prepare(kit.WAVS)

    def prepare(self, names):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            for name in names:
                archive.writestr(name, self.wav)
        self.raw = buf.getvalue()
        for path, chunk in zip(self.paths, (self.raw[:100], self.raw[100:])):
            with zipfile.ZipFile(path, "w") as part:
                part.writestr("block.bin", chunk)
        manifest = {
            "version": kit.VERSION,
            "parts": [kit.sha(p) for p in self.paths],
            "sha256": hashlib.sha256(self.raw).hexdigest(),
        }
        (self.work / kit.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")

    def test_resume_and_preserve_unrelated_files(self):
        kit.join(self.work)
        note = self.work / "Owner/note.txt"
        note.write_bytes(b"keep")
        (self.work / kit.WAVS[0]).unlink()
        kit.join(self.work)
        self.assertEqual((self.work / kit.ARCHIVE).read_bytes(), self.raw)
        self.assertTrue(all((self.work / n).read_bytes() == self.wav for n in kit.WAVS))
        self.assertEqual(note.read_bytes(), b"keep")

    def test_missing_and_damaged_part(self):
        self.paths[0].unlink()
        with self.assertRaises(ValueError):
            kit.join(self.work)
        self.paths[0].write_bytes(b"broken")
        with self.assertRaises(ValueError):
            kit.join(self.work)
        self.assertFalse((self.work / "Owner").exists())
        self.assertFalse((self.work / kit.ARCHIVE).exists())

    def test_conflict_prevents_partial_install(self):
        for name in (kit.WAVS[-1], kit.ARCHIVE):
            dest = self.work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                kit.join(self.work)
            self.assertEqual(dest.read_bytes(), b"keep")
            self.assertFalse((self.work / kit.WAVS[0]).exists())
            dest.unlink()

    def test_unsafe_path_even_with_matching_hashes(self):
        self.prepare((*kit.WAVS[:-1], "../outside.wav"))
        with self.assertRaises(ValueError):
            kit.join(self.work)
        self.assertFalse((self.work.parent / "outside.wav").exists())
        self.assertFalse((self.work / "Owner").exists())


if __name__ == "__main__":
    unittest.main()
