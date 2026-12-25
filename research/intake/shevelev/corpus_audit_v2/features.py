"""Инвентаризация уже измеренного. Без нового ASR, расчёта признаков или замены null."""

import csv
import math

from .evidence import ROOT, checked, read, require

IB = ROOT / "data/processed/S2-prep/pilot.json"
DICTIONARY = ROOT / "research/features/feature_dictionary.csv"
SUMMARY = ROOT / "research/features/pilot_summary.csv"
BASELINES = ROOT / "data/interim/shevelev/733becf48a94cd75661a1073/analysis"
VERSIONS = {
    IB: "39e244063fe0e0d177408982cc3d94be24ff646d38d8a25a2b7b71686640994c",
    DICTIONARY: "df66d325e58d1474a6b13b1811070b53e7d2f0b4c5e608c73800dd8c0d3f6130",
    SUMMARY: "103b4584c9ec79ac62207c602ded22e6a08e85389029b85e98e82b13ad3368a9",
}


def count(items, key):
    values = [item.get(key) for item in items if item.get(key) is not None]
    require(
        all(type(v) in (float, int) and math.isfinite(v) for v in values),
        "Числовой формат признака",
    )
    return {
        "present": len(values),
        "missing": len(items) - len(values),
        "total": len(items),
    }


def inventory(groups, ib, cz):
    for path, h in VERSIONS.items():
        checked(path, h)
    with DICTIONARY.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    with SUMMARY.open(encoding="utf-8-sig") as f:
        control = {r["feature_id"]: r for r in csv.DictReader(f)}
    fields = {r["feature_id"] for r in rows if r["status"] == "computed"}
    require(
        len(rows) == len({r["feature_id"] for r in rows}) == 34
        and len(fields) == 30
        and set(control) == fields,
        "Словарь",
    )
    pilot = read(IB)["rows"]
    by = {p["conversation_id"]: p["values"] for p in pilot}
    require(
        len(by) == len(pilot) == len(ib) == 5 and set(by) == {r["id"] for r in ib}, "IB"
    )
    for r in ib:
        vals = by[r["id"]]
        require(
            set(vals) == fields
            and abs(vals["duration_s"] - r["duration_samples"] / 16000) < 0.00001,
            "Пара IB",
        )
    old = {}
    for r in groups["all"]:
        path = BASELINES / (r["id"] + ".json")
        checked(path, r["trace"]["old_analysis"])
        prev = read(path)
        v = prev["baseline30"]
        require(
            prev["source_sha256"] == r["sha256"]
            and prev["case_group"] == r["group"]
            and prev["call_id"] == r["id"]
            and set(v) == fields
            and abs(v["duration_s"] * 1000 - r["duration_ms"]) < 0.01,
            "Привязка признаков",
        )
        old[r["code"]] = v
    output = []
    for item in rows:
        key = item["feature_id"]
        stats = {
            k: count([old[r["code"]] for r in sub], key) for k, sub in groups.items()
        }
        stats["ib"] = count(list(by.values()), key)
        if key in fields:
            for field in ("present", "missing"):
                require(
                    stats["ib"][field] == int(control[key][field]), "Контроль пилота"
                )
        require(
            stats["all"]["present"] == (47 if key == "duration_s" else 0),
            "Изменился baseline30",
        )
        note = (
            "Продолжительность всей версии с закрытиями и вставками, не время речи."
            if key == "duration_s"
            else "Нет в расчёте. " + item["limitation"]
            if key not in fields
            else "Исходный расчёт моно не разделяет роли. При пересчёте нужны проверенные роли и окна без разрывов."
        )
        output.append(
            {
                "feature": key,
                "ru": item["name_ru"],
                "status": item["status"],
                "family": item["group"],
                "counts": stats,
                "reason": note,
                "verified_training_pairs": 0,
                "catalog": {
                    "audio_values": None,
                    "descriptive_times": len(cz) if key == "duration_s" else None,
                    "reason": "Нет звука, текст не подтверждён как дословный.",
                },
            }
        )
    return output
