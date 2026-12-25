"""Проверка личного ZIP, только чтение. Можно запускать автономно на Python 3.11+."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

ARCHIVE = "DialogLab-Corpus-Results-v1.zip"
BOOK = "DialogLab-Corpus-v1.xlsx"
REPORT = "DialogLab-Corpus-v1.pdf"
FILE_DIGEST = "5b958724b8788ee4ce415de69447c336cb081c1e5fff990cfe2c6b2d969fd21b"
INPUT_DIGEST = "1b9356fb740f4b8f350276e20d01418141e381b1e83aa94962419adf17057a93"
SUMMARY_DIGEST = "7b5a5b12a4fc08fa994b9969734914892a47d2d5f21a2cc6cb242c03530acf1d"


FLOW_DIGEST = "3dcf758ecd2710fc8c9275f13dd9deae6e4887713727d6f744fc06d9131214f7"
RESULT_DIGEST = "222e732e1afdf19eb835525e23e1f5c70d124d845fcb3a25bdc060e419f42e83"


def expect(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def allowed(name):
    if name in {
        BOOK,
        REPORT,
        "README.txt",
        "SHA256SUMS.txt",
        "check_zip.py",
        "flow.csv",
        "method.md",
        "report.md",
        "evidence/evidence.sha256.json",
    }:
        return True
    return bool(
        re.fullmatch(
            r"v1/(?:(?:summary|receipts|registry)\.json|(?:checks|masks|register|visibility|windows)\.csv|SHA256SUMS\.txt)"
            r"|evidence/(?:checks|receipts)/T[0-9]{2}\.jsonl"
            r"|evidence/checks/[a-z0-9-]+\.http"
            r"|evidence/notes/(?:[MT][0-9]{2}|final|ib|review)\.json",
            name,
        )
    )


def archive_files(raw):
    expect(len(raw) < 8_000_000, "Размер ZIP")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        expect(
            len(names) == len(set(names)) and all(allowed(n) for n in names),
            "Неожиданные пути или повтор файла",
        )
        expect(
            sum(k.file_size for k in z.infolist()) < 16_000_000
            and all((k.external_attr >> 28) in (0, 8) for k in z.infolist()),
            "Тип или размер файлов",
        )
        expect(z.testzip() is None, "CRC ZIP")
        files = {k: z.read(k) for k in names}
    sums = "".join(
        f"{sha(files[k])}  {k}\n" for k in sorted(files) if k != "SHA256SUMS.txt"
    )
    expect(files["SHA256SUMS.txt"] == sums.encode(), "Контрольные суммы комплекта")
    return files


def verify(raw):
    files = archive_files(raw)
    expect(
        all(
            key in files
            for key in (
                BOOK,
                REPORT,
                "README.txt",
                "method.md",
                "report.md",
                "check_zip.py",
                "v1/SHA256SUMS.txt",
                "flow.csv",
                "evidence/evidence.sha256.json",
            )
        ),
        "Неполный комплект",
    )
    expect(
        sha(files["flow.csv"]) == FLOW_DIGEST
        and sha(files["v1/SHA256SUMS.txt"]) == RESULT_DIGEST,
        "Версия таблиц",
    )
    expect(
        sha(files["v1/registry.json"]) == FILE_DIGEST
        and sha(files["v1/summary.json"]) == SUMMARY_DIGEST,
        "Версия реестра",
    )
    expect(
        sha(files["evidence/evidence.sha256.json"]) == INPUT_DIGEST, "Версия наблюдений"
    )
    evidence = json.loads(files["evidence/evidence.sha256.json"])
    expect(
        len(evidence) == 192
        and all(sha(files["evidence/" + k]) == v for k, v in evidence.items()),
        "Наблюдения",
    )
    expect(
        {name for name in files if name.startswith("evidence/")}
        == {"evidence/evidence.sha256.json"} | {"evidence/" + k for k in evidence},
        "Дополнительные файлы",
    )
    inventory = "".join(
        f"{sha(files[k])}  {k[3:]}\n"
        for k in sorted(files)
        if k.startswith("v1/") and k != "v1/SHA256SUMS.txt"
    )
    expect(
        inventory.encode() == files["v1/SHA256SUMS.txt"], "Контрольные суммы реестра"
    )
    summary = json.loads(files["v1/summary.json"])
    data = json.loads(files["v1/registry.json"])
    expect(data["summary"] == summary and summary["protected_test"] is False, "Сводка")
    rows = data["records"]
    main = rows[:47]

    def csv_rows(name):
        return list(
            csv.DictReader(
                io.StringIO(files["v1/" + name + ".csv"].decode("utf-8-sig")),
                delimiter=";",
            )
        )

    expect(
        [r["code"] for r in rows]
        == [r["code"] for r in csv_rows("register")]
        == [f"T{i:02}" for i in range(53)],
        "Порядок",
    )
    expect(sum(len(r["masks"]) for r in main) == len(csv_rows("masks")) == 164, "Маски")
    slots = {(r["code"], r["field"], r["visibility"]) for r in csv_rows("visibility")}
    expect(
        len(slots) == 423
        and slots
        == {(r["code"], z["field"], z["state"]) for r in main for z in r["support"]},
        "Опоры",
    )
    expect(
        all(
            0
            <= r["strict_ms"]
            <= r["timing_ms"]
            <= r["open_ms"]
            <= r["duration_ms"] - r["muted_ms"]
            for r in main
        ),
        "Длительности",
    )
    expect(
        sum(r["muted_ms"] for r in main) == 981060
        and sum(r["duration_ms"] for r in main) == 4207810,
        "Время SH",
    )
    expect(
        len({r["group"] for r in main}) == 42
        and len({r["component"] for r in main}) == 10,
        "Группы",
    )
    for level, expected in (("contact", 20), ("part", 16), ("service", 2)):
        expect(
            sum(r["level"] == level and r["layer"] != "reserve" for r in main)
            == expected,
            "Отбор",
        )
    expect(len(files["flow.csv"].splitlines()) == 141, "Покрытие")
    expect(
        files[REPORT].startswith(b"%PDF-")
        and files[REPORT].rstrip().endswith(b"%%EOF"),
        "PDF",
    )
    with zipfile.ZipFile(io.BytesIO(files[BOOK])) as doc:
        expect(sum(z.file_size for z in doc.infolist()) < 16_000_000, "Размер книги")
        sheets = [
            k
            for k in doc.namelist()
            if re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", k)
        ]
        expect(
            len(sheets) == 12 and len(doc.namelist()) == len(set(doc.namelist())),
            "Состав книги",
        )
        expect(
            all(not re.search(rb"<f(?:\s|/?>)", doc.read(k)) for k in sheets), "Формулы"
        )
        expect(
            doc.testzip() is None
            and not any(
                "vba" in k.lower() or "externallinks" in k.lower()
                for k in doc.namelist()
            ),
            "Книга",
        )
        expect(
            all(
                b'TargetMode="External"' not in doc.read(k)
                for k in doc.namelist()
                if k.endswith(".rels")
            ),
            "Внешние ссылки",
        )
    return len(files)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path, nargs="?", default=Path(ARCHIVE))
    opts = cli.parse_args()
    expect(opts.path.stat().st_size < 8_000_000, "Размер ZIP")
    check = opts.path.read_bytes()
    print("Проверено файлов", verify(check))
    print("SHA-256", sha(check))
