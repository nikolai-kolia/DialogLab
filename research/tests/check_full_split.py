"""Integrity, restart and damage tests in a temporary directory on Linux or Wine."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
W = ROOT / "private/S2-audio-full"


def run(folder, wine):
    files = json.loads((folder / "split.json").read_bytes())
    with tempfile.TemporaryDirectory(prefix="Проверка DL ") as td:
        root = Path(td)
        for name, h in files.items():
            f = folder / name
            assert (
                hashlib.sha256(f.read_bytes()).hexdigest() == h
                and f.stat().st_size <= 30 * 2**20
            )
            shutil.copyfile(f, root / name)
        work = root / "DialogLab-01"
        with zipfile.ZipFile(root / "DialogLab-01.zip") as z:
            z.extractall(work)
        cmd = (
            [str(wine), "cmd.exe", "/c", "Start.bat", "--check"]
            if wine
            else [sys.executable, "-I", "unpack.py", "--check"]
        )

        def execute(success):
            p = subprocess.run(
                cmd,
                cwd=work,
                timeout=80,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                check=False,
            )
            if (p.returncode == 0) != success:
                raise RuntimeError(
                    (p.stdout + p.stderr).decode(errors="replace")[-700:]
                )
            if success:
                assert (
                    hashlib.sha256((folder / "DialogLab-Full.zip").read_bytes())
                    .hexdigest()
                    .encode()
                    in p.stdout
                )

        part = root / "DialogLab-02.zip"
        b = part.read_bytes()
        part.unlink()
        execute(False)
        part.write_bytes(b[:-1] + bytes([b[-1] ^ 1]))
        execute(False)
        assert not list(work.glob("DialogLab-*"))
        part.write_bytes(b)
        execute(True)
        (dest,) = work.glob("DialogLab-*")
        with zipfile.ZipFile(folder / "DialogLab-Full.zip") as z:
            assert all((dest / k).read_bytes() == z.read(k) for k in z.namelist())
        assert (dest / "start.html").is_file()
        sample = dest / "Full/review.json"
        sample.write_text("sentinel")
        execute(True)
        assert sample.read_text() == "sentinel"
        print(
            "Parts, SHA-256, missing/damaged rejection, unpack and restart OK",
            len(files),
            "Wine" if wine else "Linux",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--partial", action="store_true")
    p.add_argument("--wine", type=Path)
    opt = p.parse_args()
    run(W / ("partial" if opt.partial else "delivery"), opt.wine)
