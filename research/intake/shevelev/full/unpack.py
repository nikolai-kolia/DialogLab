"""Offline Windows assembler. Only the authenticated, complete ZIP can be unpacked."""

import argparse
import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def unpack(here):
    conf = json.loads((here / "parts.json").read_bytes())
    dest = here / ("DialogLab-" + conf["zip"][:12])
    with tempfile.TemporaryDirectory(dir=here) as temp:
        tmp = Path(temp)
        archive = tmp / "Full.zip"
        with archive.open("xb") as f:
            for name, expected in conf["parts"].items():
                path = next(
                    (d / name for d in (here, here.parent) if (d / name).is_file()),
                    None,
                )
                check(path, "Не найден файл " + name)
                raw = path.read_bytes()
                check(digest(raw) == expected, "Скачайте заново " + name)
                with zipfile.ZipFile(path) as piece:
                    check(
                        piece.namelist() == ["block.bin"]
                        and piece.getinfo("block.bin").file_size <= 30 * 2**20,
                        "Формат " + name,
                    )
                    f.write(piece.read("block.bin"))
                print(name, "OK")
        check(
            digest(archive.read_bytes()) == conf["zip"],
            "Не совпадает SHA-256 собранного архива",
        )
        print("SHA-256", conf["zip"])
        with zipfile.ZipFile(archive) as z:
            check(z.testzip() is None, "Ошибка ZIP")
            if dest.exists():
                for name in z.namelist():
                    f = dest / name
                    check(
                        f.is_file() and f.read_bytes() == z.read(name),
                        "Существующая папка изменена. Сохраните её и распакуйте в новой папке.",
                    )
            else:
                z.extractall(tmp / "new")
                (tmp / "new").rename(dest)
        return dest


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    try:
        folder = unpack(Path(__file__).resolve().parent)
        print("Готово", folder)
        if not args.check:
            os.startfile(str(folder / "start.html"))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
        print("Ошибка сборки.", str(e))
        raise SystemExit(1)
