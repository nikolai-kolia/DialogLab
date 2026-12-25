"""Поставка владельцу. Воспроизведение в памяти, никакой перезаписи прежних данных."""

import argparse
import io
import json
import os
from pathlib import Path
from zipfile import ZipFile

from .clips import AREA, require, sha
from .case import technical
from .sources import sources, keep, dump
from .media import transports
from .queue import build_page, observations
from .review import secondary, statistics
from .tables import pack, workbook

HERE = Path(__file__).parent


def receipt(files):
    return "".join(
        sha(blob) + "  " + name + "\n" for name, blob in sorted(files.items())
    ).encode()


def archive(files):
    for k, b in files.items():
        require(len(b) < 32 * 1024 * 1024 and len(b) > 0, "Размер файла " + k)
    all_files = dict(files)
    all_files["SHA256SUMS.txt"] = receipt(files)
    out = pack(all_files)
    require(len(out) <= 30 * 1024 * 1024, "Размер выдачи")
    with ZipFile(io.BytesIO(out)) as z:
        require(
            z.testzip() is None and {k: z.read(k) for k in z.namelist()} == all_files,
            "Проверка ZIP",
        )
    return out


def build():
    data = sources()
    case = technical(data)
    for name, b in case.items():
        keep(AREA / "work/case" / name, b)
    _, prior = observations(data)
    review = secondary(data, prior)
    info = json.loads(case["TECHNICAL.json"])
    stats = statistics(data, review, info, json.loads(case["DIFF.json"]))
    meta, page, more = build_page(data, transports(data))
    docs = {
        "Review.html": page,
        "Study.xlsx": workbook(review, stats, info),
        "QUEUE.json": dump(meta),
        "Review-47.json": dump(review),
        "Study-metrics.json": dump(stats),
        "VERIFY.py": (HERE / "verify_owner.py").read_bytes(),
        "START.txt": (HERE / "OWNER_RU.md")
        .read_text(encoding="utf-8")
        .replace("\n", "\r\n")
        .encode("utf-8-sig"),
    }
    for name, b in case.items():
        docs["candidate/" + name] = b
    extra = {
        "Wave6.dlm": more,
        "START.txt": (
            "Только владельцу, дополнение к Owner-Pilot.zip. Извлеките Wave6.dlm и выберите его через «Подключить ещё 6 или WAV» в Review.html. Суммы проверяются автоматически. Для расширенного плана, без разрешения на выдачу.\r\n"
        ).encode("utf-8-sig"),
    }
    return {"Owner-Pilot.zip": archive(docs), "Owner-Plus6.zip": archive(extra)}, dump(
        stats
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Сравнить с поставкой")
    args = parser.parse_args()
    packages, stat = build()
    for name, b in packages.items():
        path = AREA / "delivery" / name
        if args.check:
            require(path.read_bytes() == b, "Другая поставка " + name)
        else:
            keep(path, b)
        print(name, len(b), sha(b))
    keep(AREA / "work/safe-metrics.json", stat)
