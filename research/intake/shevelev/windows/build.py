"""Сборка двух переносимых ZIP из принятой партии и проверенного дистрибутива CPython."""

import argparse
import json
from pathlib import Path
import tarfile
import zipfile
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent))
from intake import sha, load_batch, require

BATCH = "733becf48a94cd75661a1073"
RUNTIME_SHA = "952f83b16f7e8023bac5e1c48dba9e4c1b9a14d63341eb5433c05869093acb97"
RUNTIME_URL = "https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.12.16%2B20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"


def add(z, name, data):
    # Fixed ZIP metadata keeps the transfer checksum stable across checkouts and time zones.
    info = zipfile.ZipInfo(name, date_time=(2026, 12, 7, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100600 << 16
    z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)


def build(out, runtime):
    require(sha(runtime) == RUNTIME_SHA, "Неверная версия Windows runtime")
    batch = ROOT / "data/raw/shevelev" / BATCH
    receipt, rows, _ = load_batch(batch)
    delivery = ROOT / "research/data/shevelev_delivery_receipt.json"
    split = json.loads(delivery.read_bytes())
    require(
        sha(batch / "receipt.json") == split["intake_receipt_sha256"]
        and set(rows) == set(receipt["checked_ids"]),
        "Неполная партия",
    )
    pinned = json.loads(
        (ROOT / "research/data/shevelev_signal_summary.json").read_bytes()
    )
    require(
        {r["call_id"] for r in pinned} == set(rows), "Не хватает результатов анализа"
    )
    private = [
        batch / "receipt.json",
        *(batch / "metadata" / n for n in receipt["metadata_sha256"]),
    ]
    for r in pinned:
        path = (
            ROOT
            / "data/interim/shevelev"
            / BATCH
            / "analysis"
            / (r["call_id"] + ".json")
        )
        require(
            sha(path) == r["analysis_sha256"], "Анализ отличается от принятого S2-data"
        )
        private.append(path)
    out.mkdir(parents=True, exist_ok=True)
    data = out / "DialogLab_QC_Private.zip"
    kit = out / "DialogLab_QC_Windows_x64.zip"
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for p in private:
            add(z, p.relative_to(ROOT).as_posix(), p.read_bytes())
    config = dict(
        batch=BATCH,
        receipt_sha256=sha(batch / "receipt.json"),
        manifest_sha256=sha(batch / "metadata/manifest.json"),
        private_sha256=sha(data),
        files={p.relative_to(ROOT).as_posix(): sha(p) for p in private},
    )
    with zipfile.ZipFile(kit, "w", zipfile.ZIP_DEFLATED) as z:
        with tarfile.open(runtime) as t:
            for m in t:
                if not m.isfile():
                    continue
                rel = Path(m.name).relative_to("python")
                require(".." not in rel.parts, "Путь runtime")
                add(z, "runtime/" + rel.as_posix(), t.extractfile(m).read())
        add(z, "workstation.py", (HERE / "workstation.py").read_bytes())
        add(z, "START_RU.txt", (HERE / "START_RU.md").read_bytes())
        for script in sorted(HERE.glob("*.bat")):
            add(z, script.name, script.read_text().replace("\n", "\r\n").encode())
        for p in [
            HERE.parent / "intake.py",
            *(
                HERE.parent / "editor" / n
                for n in ["server.py", "qc.py", "index.html", "editor.css", "editor.js"]
            ),
        ]:
            add(z, p.relative_to(ROOT).as_posix(), p.read_bytes())
        add(z, "transfer.json", json.dumps(config, indent=2))
        add(z, "split_receipt.json", delivery.read_bytes())
        assembler = ROOT / "data/raw/shevelev_delivery/assemble_dialoglab_shevelev.py"
        require(sha(assembler) == split["assembler_sha256"], "Сборщик отличается")
        add(z, assembler.name, assembler.read_bytes())
    for p in (kit, data):
        print(p, p.stat().st_size, sha(p))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--runtime", type=Path, required=True)
    a = p.parse_args()
    build(a.output, a.runtime)
