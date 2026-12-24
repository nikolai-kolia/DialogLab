"""Связи контактов S2 по метаданным. Не создаёт разбиений и не читает транскрипции."""

import argparse
import csv
import hashlib
import json
import math
import os
import re
import tempfile
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUTPUT = ROOT / "private/S2-owner-review/dependencies/graph.json"
INPUTS = (
    "research/data/corpus_index.json",
    "research/data/shevelev_manifest.json",
    "research/data/data_manifest.json",
    "research/intake/shevelev/full/batches.csv",
)
KEYS = ("seller_id", "client_id", "campaign_id", "video_id")
FIELDS = ("kind", "case_group", "calibration", "recurring_presenter_id", *KEYS)
# Нарастающие ограничения. Последнее проверяет зависимость по происхождению.
STEPS = {
    "episode": ("case_group",),
    "media": ("file", "pcm", "source_overlap"),
    "campaign": ("campaign_id",),
    "actor": ("actor",),
    "publication": ("video_id",),
    "presenter_scenario": ("presenter",),
}


def require(condition):
    if not condition:
        raise ValueError("Нарушена согласованность метаданных полной очереди S2")


def keyed(rows, key="call_id"):
    result = {}
    for row in rows:
        code = row[key]
        require(isinstance(code, str) and code.strip() and code not in result)
        result[code] = row
    return result


def sources(raw):
    index = keyed(json.loads(raw[0])["records"])
    sh = keyed(json.loads(raw[1])["records"])
    ib = keyed(json.loads(raw[2])["pilot"]["conversations"], "id")
    queue = keyed(csv.DictReader(raw[3].decode("utf-8-sig").splitlines()))
    require(sh and ib and sh.keys().isdisjoint(ib))
    require((sh.keys() | ib.keys()) == index.keys() == queue.keys())
    calls = {r["case_group"] for r in sh.values() if r["kind"] == "calls"}
    for code, row in index.items():
        require(isinstance(row["calibration"], bool))
        require(isinstance(row["case_group"], str) and row["case_group"].strip())
        for field in KEYS:
            value = row[field]
            require(value is None or (isinstance(value, str) and value.strip()))
        batch = queue[code]["batch"]
        if code in sh:
            record = sh[code]
            require(record["source_id"] == "SH" and row["video_id"])
            require(record["kind"] in {"calls", "context"})
            require(row["case_group"] in calls and batch != "IB")
            require((record["kind"] == "context") == (batch == "C0"))
            for field in ("case_group", "source_id", "calibration", *KEYS):
                require(row[field] == record[field])
            row["kind"] = record["kind"]
            row["recurring_presenter_id"] = record["recurring_presenter_id"]
        else:
            require(row["source_id"] == batch == "IB" and row["calibration"])
            require(len(ib[code]["audio"]) == 2)
            row["kind"] = "calibration"
    return {c: index[c] for c in sh}, {c: index[c] for c in ib}, sh, ib


def media_edges(records):
    """Сверяем хеши из манифестов. Время в источнике измерено до склейки."""
    by_hash = defaultdict(set)
    segments = defaultdict(list)

    def add(kind, digest, code):
        require(re.fullmatch("[a-f0-9]{64}", digest))
        by_hash[kind, digest].add(code)

    for code, row in records.items():
        if "audio" in row:
            for track in row["audio"]:
                add("file", track["sha256"], code)
            continue
        add("file", row["sha256"], code)
        add("pcm", row["pcm_sha256"], code)
        require(row["segments"])
        for part in row["segments"]:
            add("pcm", part["pcm_sha256"], code)
            start, end = part["source_s"]
            require(math.isfinite(end) and 0 <= start < end)
            segments[row["video_id"]].append((code, start, end))
    for (kind, _), codes in by_hash.items():
        if len(codes) > 1:
            yield kind, codes
    for parts in segments.values():
        for (c1, a, b), (c2, x, y) in combinations(parts, 2):
            if c1 != c2 and max(a, x) < min(b, y):
                yield "source_overlap", {c1, c2}


def links(rows, media):
    shared = defaultdict(set)
    for code, row in rows.items():
        for field in ("case_group", "campaign_id", "video_id"):
            if row[field]:
                shared[field, row[field]].add(code)
        # Один человек может выступать в разных ролях. null не задаёт тождества.
        for field in ("seller_id", "client_id"):
            if row[field]:
                shared["actor", row[field]].add(code)
        presenter = row.get("recurring_presenter_id")
        if presenter:
            shared["presenter", presenter].add(code)
    edges = {(kind, tuple(sorted(ids))) for kind, ids in media}
    for (kind, key), ids in shared.items():
        if kind == "presenter":
            ids = ids.union(shared.get(("actor", key), ()))
        if len(ids) > 1:
            edges.add((kind, tuple(sorted(ids))))
    return sorted(edges)


def diagnose(rows, records):
    counted = {code for code, row in rows.items() if row["kind"] != "context"}
    edges = links(rows, media_edges(records))
    # Компоненты сохраняют контекст, агрегаты считают только контакты.
    groups = {code: {code} for code in rows}
    components, profiles = {}, {}
    for step, reasons in STEPS.items():
        for reason, codes in edges:
            if reason in reasons:
                merged = set().union(*(groups[c] for c in codes))
                for code in merged:
                    groups[code] = merged
        current = sorted({tuple(sorted(groups[c])) for c in counted})
        components[step] = current
        sizes = sorted((len(counted.intersection(g)) for g in current), reverse=True)
        profiles[step] = {"count": len(sizes), "sizes": sizes}

    coverage = {}
    for field in KEYS:
        known = [rows[c] for c in counted if rows[c][field]]
        coverage[field] = {
            "contacts": len(known),
            "unknown": len(counted) - len(known),
            "episodes": len({r["case_group"] for r in known}),
            "distinct": len({r[field] for r in known}),
            "publications": len({r["video_id"] for r in known if r["video_id"]}),
        }
    summary = {
        "contacts": len(counted),
        "contexts": len(rows) - len(counted),
        "calibration": sum(rows[c]["calibration"] for c in counted),
        "segments": sum(len(r.get("segments", [])) for r in records.values()),
        "links": Counter(kind for kind, _ in edges),
        "coverage": coverage,
        "profiles": profiles,
    }
    return {
        "summary": summary,
        "edges": edges,
        "components": components,
        "records": {c: {key: r.get(key) for key in FIELDS} for c, r in rows.items()},
    }


def build():
    raw = [(ROOT / path).read_bytes() for path in INPUTS]
    sh, ib, sh_meta, ib_meta = sources(raw)
    return {
        "version": "S2-owner-groups-1",
        "inputs_sha256": {p: hashlib.sha256(b).hexdigest() for p, b in zip(INPUTS, raw)},
        "protected_test": False,
        "SH": diagnose(sh, sh_meta),
        "IB": diagnose(ib, ib_meta),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Сверить без записи")
    args = parser.parse_args()
    result = build()
    payload = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_bytes() != payload:
            raise SystemExit("Закрытая диагностика отсутствует или не совпадает")
    else:
        OUTPUT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=OUTPUT.parent, delete=False) as tmp:
            tmp.write(payload)
        os.replace(tmp.name, OUTPUT)
    print(json.dumps({s: result[s]["summary"] for s in ("SH", "IB")}, sort_keys=True))


if __name__ == "__main__":
    main()
