"""Закрытая версия 2. Сборка без сети, без изменения предыдущих каталогов."""

import argparse
import csv
import io
import os
import zipfile
from pathlib import Path

from research.annotation.comparison import schema

from ..corpus_audit.core import require
from ..corpus_audit.verify import checked, checksum, digest, encode, read
from . import brief, compute, recount, workbook
from .check_zip import ARCHIVE, BOOK, PDF, verify
from .evidence import AREA
from .tables import sheet_data

HERE = Path(__file__).resolve().parent
METHOD = Path(schema.__file__).resolve().parent
DEST = AREA / "delivery/v2"
DOCUMENTS = ("PROTOCOL.md", "WORKFLOW.md")
DATA_KEYS = (
    "files",
    "registry",
    "controls",
    "groups",
    "observable",
    "plans",
    "second",
    "incremental",
    "extension",
    "owner",
    "catalogue",
    "listening",
    "features",
    "v1_pcm",
    "provenance",
    "counts",
)


def sums(blobs):
    return "".join(f"{digest(blobs[k])}  {k}\n" for k in sorted(blobs)).encode()


def compress(blobs):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, value in sorted(blobs.items()):
            meta = zipfile.ZipInfo(name, (2026, 12, 25, 0, 0, 0))
            meta.compress_type = zipfile.ZIP_DEFLATED
            meta.create_system = 3
            meta.external_attr = 0o100600 << 16
            z.writestr(meta, value)
    return buf.getvalue()


def as_csv(table):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=";", lineterminator="\r\n")
    for row in [table["headers"], *table["rows"]]:
        require(
            all(
                not isinstance(x, str)
                or not x.lstrip().startswith(("=", "+", "-", "@"))
                for x in row
            ),
            "Формула в экспорте",
        )
        writer.writerow(row)
    return stream.getvalue().encode("utf-8-sig")


def document(text):
    """Формат выдачи v2. LF и пустая строка после последнего абзаца."""
    return (text.rstrip("\n") + "\n\n").encode("utf-8")


def payload(d):
    require(set(d) == set(DATA_KEYS) | {"version", "as_of"}, "Неожиданный ключ")
    blobs = {"data/" + key + ".json": encode(d[key]) for key in DATA_KEYS}
    blobs["data/summary.json"] = encode(compute.aggregates(d))
    tabs = sheet_data(d)
    for name, key in [
        ("visibility", "Матрица"),
        ("timing", "Слоты"),
        ("priority", "Владелец"),
        ("source_check", "ЦЗ"),
        ("observations", "Опоры"),
        ("options", "Маски"),
    ]:
        blobs["data/" + name + ".csv"] = as_csv(tabs[key])
    for name in (
        "interpretation.json",
        "owner_focus.json",
        "evidence.json",
        *read(AREA / "evidence.json"),
    ):
        blobs["evidence/" + name] = (AREA / name).read_bytes()
    for name in DOCUMENTS:
        import re

        body = (METHOD / name).read_text(encoding="utf-8")
        body = re.sub(
            r"\[([^\]]+)\]\(\.\./([a-zA-Z0-9._/-]+)\)",
            r"\1 (в проекте research/annotation/\2)",
            body,
        )
        blobs["method/" + name] = document(body)
    for name in ("REQUIREMENTS.md", "README.md"):
        blobs["method/" + name] = document((HERE / name).read_text(encoding="utf-8"))
    for name, value in schema.files().items():
        checked(METHOD / name, digest(value))
        blobs["method/" + name] = value
    for kind in schema.KINDS:
        schema.check(kind, schema.empty(kind))
    require(d["files"]["pins"]["rubric"] == schema.RUBRIC, "Хеш правил")
    blobs.update(
        {
            "VERIFY.py": (HERE / "check_zip.py").read_bytes(),
            "START_RU.txt": document(
                (HERE / "START_RU.txt").read_text(encoding="utf-8")
            ),
            BOOK: workbook.book(d),
            PDF: brief.pdf(d),
        }
    )
    blobs["SHA256SUMS.txt"] = sums(blobs)
    return blobs


def delivery(d):
    units = payload(d)
    raw = compress(units)
    report = verify(raw)
    require(report["files"] == len(units), "Внутренняя опись")
    files = {ARCHIVE: raw, **{k: units[k] for k in (BOOK, PDF)}}
    files["SHA256SUMS.txt"] = sums(files)
    return files, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    for key in ("preview", "publish", "check"):
        modes.add_argument("--" + key, action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    d = compute.collect()
    public = encode(compute.aggregates(d))
    expected = digest(public)
    files, report = delivery(d)
    if args.publish or args.check:
        from ..corpus_audit.build import publish

        require(DEST.parent.resolve() == DEST.parent, "Закрытая папка выдачи")
        if args.publish and not DEST.parent.exists():
            DEST.parent.mkdir(mode=0o700)
        if args.publish and not recount.PUBLIC.exists():
            require(
                not recount.PUBLIC.is_symlink()
                and recount.PUBLIC.parent.resolve() == recount.PUBLIC.parent,
                "Путь сводки",
            )
            with recount.PUBLIC.open("xb") as f:
                f.write(public)
        checked(recount.PUBLIC, expected)
        publish(DEST, files, args.check)
        for k, raw in files.items():
            require(checksum(DEST / k) == digest(raw), "Файл выдачи")
    print(
        encode(
            dict(
                **report,
                summary_sha256=expected,
                preview=args.preview,
                match_existing=args.check,
            )
        )
        .decode()
        .strip()
    )


if __name__ == "__main__":
    main()
