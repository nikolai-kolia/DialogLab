"""Проверка безопасной сводки v2 в чистом Git без доступа к звуку. Стандартная библиотека."""

from ..corpus_audit.core import FIELDS, VIS, require
from ..corpus_audit.verify import ROOT, checksum, digest, encode, read
from .evidence import BASE, PINS
from .plans import BUDGET, estimate

PUBLIC = ROOT / "reports/stages/S2-corpus-audit-v2.json"
PRIOR = ROOT / "reports/stages/S2-corpus-audit.json"


def verify(summary, prior):
    require(
        summary["base"] == BASE
        and summary["prior_sha256"] == digest(encode(prior)) == checksum(PRIOR)
        and summary["rubric_sha256"] == PINS["rubric"],
        "Изменён исходный срез, сводка v1 или версия рубрики",
    )
    require(
        summary["version"] == "s2-corpus-audit-2"
        and summary["counts"]
        == {
            "accepted_cz": 0,
            "labels": 0,
            "human_reviews": 0,
            "permissions_created": 0,
            "predictions": 0,
            "released": 0,
            "assignments": 0,
            "new_audio": 0,
        },
        "Граница этапа",
    )
    require(
        summary["rubric_sha256"] == checksum(ROOT / "research/annotation/rubric.md"),
        "Рубрика",
    )
    for signal in summary["targeted"].values():
        require(
            0 < signal["unique_ms"] <= signal["ms"]
            and 0 < signal["files"] <= signal["clips"],
            "Учёт пересекающихся фрагментов",
        )
    groups = summary["groups"]
    obs = summary["observable"]
    require(set(obs) == set(groups), "Группы")
    for key, g in groups.items():
        table = obs[key]
        require(
            table["n"] == g["n"] > 0
            and set(table["fields"]) == set(FIELDS)
            and 0
            <= g["strict_ms"]
            <= g["timing_ms"]
            <= g["open_ms"]
            <= g["duration_ms"] - g["muted_ms"]
            and 0
            < g["possible"]
            <= g["explicit"]
            <= g["components"]
            <= g["episodes"]
            <= g["n"],
            "Длительности и группы " + key,
        )
        for f, v in table["fields"].items():
            require(
                sum(v[s] for s in VIS) == g["n"] == v["n"]
                and all(type(v[s]) is int and v[s] >= 0 for s in VIS)
                and 0
                <= v["E_possible"]
                <= v["E_components"]
                <= v["E_episodes"]
                <= v["E"],
                key + f,
            )
        require(
            table["K_n"] == g["n"] * 8 == sum(table["K"].values())
            and all(
                table["K"][s] == sum(table["fields"][k][s] for k in FIELDS[:-1])
                for s in VIS
            ),
            "Позиция не входит в K",
        )
    for k, a, b in [
        ("all", "core", "reserve"),
        ("core", "sell", "probe"),
        ("core", "combined", "service"),
        ("combined", "contact", "aspects"),
        ("pilot", "calibration", "other"),
        *[
            (q, q + "_sell", q + "_probe")
            for q in ("contact", "aspects", "pilot", "other")
        ],
    ]:
        for key in (
            "n",
            "muted_ms",
            "open_ms",
            "duration_ms",
            "masks",
            "parts_count",
            "timing_ms",
            "strict_ms",
        ):
            require(groups[k][key] == groups[a][key] + groups[b][key], k + key)
        for field in FIELDS:
            for s in VIS:
                require(
                    obs[k]["fields"][field][s]
                    == obs[a]["fields"][field][s] + obs[b]["fields"][field][s],
                    k + field + s,
                )
    for k in FIELDS:
        require(
            obs["service"]["fields"][k]["X"] == 2
            and obs["core"]["fields"][k]["E"] == prior["visibility"]["main"][k]["E"]
            and obs["contact"]["fields"][k]["E"]
            == prior["visibility_contact"]["main"][k]["E"]
            and obs["aspects"]["fields"][k]["E"]
            == prior["visibility"]["main"][k]["E"]
            - prior["visibility_contact"]["main"][k]["E"],
            "Контроль v1 " + k,
        )
    require(
        obs["contact"]["K"]["E"] == 118
        and obs["aspects"]["K"]["E"] == 61
        and groups["core"]["duration_ms"] == 3721040
        and groups["contact"]["duration_ms"] == 2506950
        and groups["aspects"]["duration_ms"] == 1190680
        and groups["all"]["duration_ms"] == 4207810
        and groups["all"]["muted_ms"] == 981060
        and groups["all"]["parts_count"] == 57
        and groups["all"]["masks"] == 164,
        "Контроль длительностей",
    )
    require(
        summary["cz"]["audio_received"] == 0
        and summary["cz"]["all"]
        == {"n": 29, "projects": 27, "urls": 21, "duration_s": 1990}
        and sum(x["duration_s"] for x in summary["cz"]["by_scope"].values()) == 1990,
        "ЦЗ",
    )
    cz = summary["cz"]
    for cut in (cz["by_scope"].values(), cz["historic"].values(), cz["uncertainty"]):
        # Число URL в поднаборах неаддитивно.
        for key in ("n", "duration_s"):
            require(sum(r[key] for r in cut) == cz["all"][key], "Поднаборы ЦЗ")
    schedules = summary["scenarios"]
    require(
        set(schedules)
        == {f"{v}-{n}x{k}" for v in ("input", "v2") for n in (4, 5, 6) for k in (4, 6)},
        "Двенадцать вариантов",
    )
    for key, p in schedules.items():
        n, k = p["people"], p["block"]
        a = p["all"]
        o = p["other"]
        require(
            key.endswith(f"{n}x{k}")
            and len(p["ms"]) == n
            and min(p["ms"]) == p["min_audio_ms"]
            and max(p["ms"]) == p["max_audio_ms"]
            and sum(p["ms"]) == p["team_audio_ms"] == 2 * a["audio_ms"]
            and p["forms"] == n * k == 2 * a["count"] == 2 * a["episodes"]
            and p["other_forms"] == n * k - 4 == 2 * o["count"] == 2 * o["episodes"]
            and a["audio_ms"] == o["audio_ms"] + groups["calibration"]["duration_ms"]
            and a["E"] == o["E"] + obs["calibration"]["K"]["E"]
            and a["sell"] == o["sell"] + 2
            and all(
                a["fields"][f] == o["fields"][f] + obs["calibration"]["fields"][f]["E"]
                for f in FIELDS
            ),
            "Загрузка " + key,
        )
        for q in (a, o):
            require(
                sum(q["fields"][f] for f in FIELDS[:-1]) == q["E"]
                and all(0 <= q["fields"][f] <= q["count"] for f in FIELDS),
                "Число E",
            )
        require(
            p["central_total_ms"] <= n * p["central_max_ms"]
            and p["central_total_ms"] == sum(estimate(d, k) for d in p["ms"])
            and p["central_max_ms"]
            == estimate(max(p["ms"]), k)
            == BUDGET - p["margin_ms"],
            "Центральная гипотеза",
        )
        require(
            len(p["sensitivity"]) == 9
            and {(x["form_min"], x["replay_pct"]) for x in p["sensitivity"]}
            == {(m, r) for m in (1, 2, 3) for r in (0, 20, 50)},
            "Чувствительность",
        )
        for x in p["sensitivity"]:
            vals = [estimate(d, k, x["form_min"], x["replay_pct"]) for d in p["ms"]]
            require(
                sum(vals) == x["team_ms"] and max(vals) == x["max_ms"],
                "Чувствительность " + key,
            )
    for k, sub in [("pilot", "all"), ("other", "other"), ("short", "all")]:
        p = schedules["v2-6x4" if k == "short" else "v2-6x6"][sub]
        require(
            p["E"] == obs[k]["K"]["E"]
            and p["audio_ms"] == groups[k]["duration_ms"]
            and all(
                p["fields"][name] == obs[k]["fields"][name]["E"] for name in FIELDS
            ),
            "Состав волны",
        )
    require(
        len(summary["features"]) == 34
        and sum(f["IB"] for f in summary["features"]) == 150
        and sum(f["SH"] for f in summary["features"]) == 47,
        "Опись расчётов",
    )
    return {
        "groups": len(obs),
        "fields": len(obs) * len(FIELDS),
        "plans": len(schedules),
        "features": len(summary["features"]),
    }


if __name__ == "__main__":
    print(verify(read(PUBLIC), read(PRIOR)))
