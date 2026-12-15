"""Split only a sealed offline build. Testable Windows CPython from the old QC kit."""

import argparse
import os
import zipfile

from capture import HERE, ROOT, W, enc, read, require, save, sha


def add(z, name, raw, method=zipfile.ZIP_DEFLATED):
    z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), raw, compress_type=method)


def split(folder):
    archive = folder / "DialogLab-Full.zip"
    require(
        sha(archive) == read(folder / "release.json")["files"][archive.name],
        "Changed release",
    )
    runtime = ROOT / "private/S2-QC-delivery/DialogLab_QC_Windows_x64.zip"
    require(
        sha(runtime)
        == "03a6074c14ecc1dd6265bc6c520e03ac5727c2f1b177a8a3ea4cd1ee68153a2e",
        "Changed runtime",
    )
    parts = {}
    with archive.open("rb") as f:
        while block := f.read(29 * 2**20):
            name = f"DialogLab-{len(parts) + 2:02}.zip"
            with zipfile.ZipFile(folder / name, "w") as z:
                add(z, "block.bin", block, zipfile.ZIP_STORED)
            parts[name] = sha(folder / name)
    start = "DialogLab-01.zip"
    with zipfile.ZipFile(folder / start, "w") as z, zipfile.ZipFile(runtime) as rt:
        for name in sorted(rt.namelist()):
            if name.startswith("runtime/"):
                add(z, name, rt.read(name))
        add(
            z,
            "Start.bat",
            (HERE / "Start.bat").read_text().replace("\n", "\r\n").encode(),
        )
        add(z, "unpack.py", (HERE / "unpack.py").read_bytes())
        add(z, "parts.json", enc({"parts": parts, "zip": sha(archive)}))
        add(
            z,
            "START_RU.txt",
            (
                f"Все ZIP с номерами от 01 до {1 + len(parts):02d} положите в одну личную папку. Извлеките только 01 в подпапку и запустите Start.bat. Не извлекайте block.bin. Если страница не открылась, откройте start.html в созданной папке DialogLab. Для повторного входа используйте тот же start.html. Подробности в Full/README_RU.md.\r\n"
            ).encode("utf-8-sig"),
        )
    pieces = {start: sha(folder / start), **parts}
    for n, h in pieces.items():
        size = (folder / n).stat().st_size
        require(size < 30 * 2**20, "Part too large")
        print(n, size, h)
    save(folder / "split.json", pieces, False)
    return pieces


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--partial", action="store_true")
    split(W / ("partial" if p.parse_args().partial else "delivery"))
