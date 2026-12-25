"""Чтение зафиксированных поставок без распаковки и записи в их каталоги."""

import io
import json
import zipfile
from pathlib import Path
from ..corpus_audit_v2.check_zip import verify, compare_owner_pair
from .clips import AREA, ROOT, require, sha, pcm

BASE = ROOT / "private"
OLD = BASE / "S2-owner-review/results"
EDGES = BASE / "S2-edges/delivery"
V2 = BASE / "S2-corpus-audit-v2/delivery/v2/DialogLab-S2-Audit-v2.zip"
AUDIT_SHA = "db275d237f5730e59925504a2af17b38d4095cda6ae34e8b91dd64cfe3af146c"
BOUNDARY_SHA = "a2bbac0a3f16422b98ff9fabfcb63f6a4dccd5f2bdd755d114c23a52a9a483bd"
SCREEN_SHA = "000c24920e2dd548d723e447f31029dfdd9ca78cbfc6748118843bda743f6097"
VERSION = "owner-derived-2-T01-B"
OLD_VERSION = "owner-derived-1"


def read(f):
    return json.loads(f.read_bytes())


def dump(obj):
    return (
        json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        + "\n"
    ).encode()


def keep(path, content):
    """Только новый файл в закрытой области либо байтовое совпадение."""
    path = Path(path)
    require(
        path.resolve().is_relative_to(AREA.resolve()) and not path.is_symlink(),
        "Закрытая область",
    )
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == content, f"Уже есть другая версия {path.name}")
    else:
        with path.open("xb") as f:
            f.write(content)
    return path


def sources():
    audit = V2.read_bytes()
    require(sha(audit) == AUDIT_SHA, "Сверьте закрытый ZIP с отчётом v2")
    pair = (EDGES / "Owner-T00-T01.zip").read_bytes()
    receipt = verify(audit)
    receipt["pair"] = compare_owner_pair(audit, pair)
    with zipfile.ZipFile(io.BytesIO(audit)) as z:
        data = {
            name: json.loads(z.read(f"data/{name}.json"))
            for name in ("registry", "plans", "listening", "owner", "files")
        }
    with zipfile.ZipFile(io.BytesIO(pair)) as z:
        for line in z.read("SHA256SUMS.txt").decode().splitlines():
            h, name = line.split("  ")
            require(sha(z.read(name)) == h, "Сверка архива пары")
        receipt["masks_sha256"] = sha(z.read("MASKS.json"))
        masks = json.loads(z.read("MASKS.json"))
    proposal = (EDGES / "Boundary-proposals.json").read_bytes()
    require(
        sha(proposal) == BOUNDARY_SHA
        and json.loads(proposal)["report_sha256"]
        == masks["source_sha256"]["Report.html"],
        "Происхождение предложения",
    )
    for name, h in masks["source_sha256"].items():
        f = (
            OLD / "summary" / name
            if name == "records.json"
            else OLD.parent / "delivery" / name
        )
        require(sha(f.read_bytes()) == h, "Исходный комплект владельца " + name)
    require(
        sha((Path(__file__).parent.parent / "owner/owner_review.py").read_bytes())
        == SCREEN_SHA,
        "Алгоритм экранирования",
    )
    require(
        masks["dl_full_1_lock"]
        == read(BASE / "S2-audio-full/delivery/release.json")["lock"],
        "Сменился lock",
    )
    rows = {r["code"]: r for r in data["registry"]}
    records = {}
    for code, row in rows.items():
        raw = (OLD / code / "record.json").read_bytes()
        record = json.loads(raw)
        require(
            sha(raw) == row["record_sha256"]
            and record["code"] == code
            and record["version"] == row["version"] == OLD_VERSION
            and record["parent"] == masks["dl_full_1_lock"]
            and record["masks"] == [m["span"] for m in row["masks"]]
            and record["wav_sha256"] == row["wav_sha256"]
            and record["bounds"] == row["bounds"],
            "Связь v2 с record.json " + code,
        )
        records[code] = record
    require(len(records) == 47, "Состав реестра")
    return dict(
        rows=rows,
        records=records,
        receipt=receipt,
        masks=masks,
        proposal=json.loads(proposal),
        **data,
    )


def from_owner(row):
    raw = (OLD / row["code"] / "candidate.wav").read_bytes()
    require(sha(raw) == row["wav_sha256"], "Изменён WAV " + row["code"])
    x = pcm(raw)
    require(
        len(x) == row["duration_ms"] * 32
        and all(
            not any(x[a * 32 : b * 32]) for a, b in (m["span"] for m in row["masks"])
        ),
        "Маска или длительность",
    )
    return raw
