"""Знаменатели для 3.1 и сверка реестра без аудио. Не строит признаки или разбиения."""

import csv
import io
import json
from collections import Counter

from . import core as c
from . import verify as v

COLUMNS = (
    "filter",
    "stratum",
    "records",
    "episodes",
    "videos",
    "linked_sets",
    "shared_buyer_scenario",
    "duration_ms",
    "muted_ms",
    "without_masks_ms",
    "open_ms",
    "timing_ms",
    "strict_ms",
    "whole_seller_turns",
    "all_seller_turns",
    "open_seller_ms",
    "all_seller_ms",
    "blocked_for_specific_review",
)
PUBLIC_FLOW = v.ROOT / "reports/stages/S2-corpus-audit.csv"


def counts(rows):
    return [
        len(rows),
        *(
            len({r[k] for r in rows})
            for k in ("group", "video", "component", "hypothetical_component")
        ),
        sum(r["duration_ms"] for r in rows),
        sum(r["muted_ms"] for r in rows),
        sum(r["duration_ms"] - r["muted_ms"] for r in rows),
        *(
            sum(r[k] or 0 for r in rows)
            for k in (
                "open_ms",
                "timing_ms",
                "strict_ms",
                "seller_whole",
                "seller_turns",
                "seller_open_ms",
                "seller_ms",
                "copy_alert",
            )
        ),
    ]


def flow(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    selections = c.selections(rows)
    for i, k in enumerate(c.FIELDS):
        selections[k + "_visible"] = [r for r in rows if r["obs"][i] == "E"]
    for key, filtered in selections.items():
        for layer in ("total", "sell", "probe", "main", "reserve"):
            selected = [
                r
                for r in filtered
                if layer == "total"
                or r["layer"] == layer
                or layer == "main"
                and r["layer"] != "reserve"
            ]
            writer.writerow([key, layer, *counts(selected)])
    return out.getvalue().encode()


def recount(doc):
    """Не брать секундомеры или уровни отбора из готовых сумм."""
    rows = doc["records"]
    s = doc["summary"]
    c.require([r["code"] for r in rows] == [f"T{i:02}" for i in range(53)], "Реестр")
    c.require(len({r["id"] for r in rows}) == len(rows), "Повтор идентификатора")
    c.require(
        s["version"] == c.VERSION
        and s["evidence_sha256"] == v.EVIDENCE_SHA
        and s["analysis_lock"] == v.LOCK,
        "Другая версия",
    )
    c.require(
        rows[47]["group"] == rows[29]["group"] and rows[47]["layer"] == "context",
        "Справочная запись",
    )
    c.require(
        all(
            r["layer"] == "tech" and r["level"] == "technical" and r["source"] == "IB"
            for r in rows[48:]
        ),
        "Статус IB",
    )
    c.require(
        all("obs" not in r and "masks" not in r for r in rows[47:]),
        "Наблюдаемость только по копиям",
    )
    c.require(
        s["cz"]["received"] == 0 and s["cz"]["unique_available"] is None, "Число CZ"
    )
    c.require(
        s["released"] == s["expert_forms"] == s["human_qc_issued"] == 0
        and not s["protected_test"],
        "Доступ",
    )
    main = rows[:47]
    old = [
        {
            key: r[key]
            for key in (
                "component",
                "documented_component",
                "hypothetical_component",
                "connected_to_calibration",
                "order",
                "in_group",
                "episode_order",
            )
        }
        for r in main
    ]
    c.graph_map(main)
    for mapping, r in zip(old, main, strict=True):
        code = r["code"]
        c.require(all(r[k] == w for k, w in mapping.items()), "Граф " + code)
        c.require(
            r["layer"]
            == c.layer(
                {"kind": "calls", "origin": r["origin"], "seller_id": r["seller_id"]}
            ),
            "Группа",
        )
        c.require(
            (r["seller"] is not None) == (r["role_in_copy"] == "clear")
            and (not r["seller"] or [r["seller"]] == r["previous_sellers"]),
            "Цель " + code,
        )
        masks = [m["span"] for m in r["masks"]]
        policy = r["timing_policy"]
        windows = c.partition(r["bounds"], masks, policy["comment"])
        timing = [] if policy["speed"] else windows
        strict = c.without(timing, policy["caution"])
        c.require(
            windows == policy["open_windows"]
            and timing == policy["timing"]
            and strict == policy["strict"],
            "Склейка " + code,
        )
        c.require(
            [c.length(q) for q in (r["bounds"], masks, windows, timing, strict)]
            == [
                r[k]
                for k in (
                    "duration_ms",
                    "muted_ms",
                    "open_ms",
                    "timing_ms",
                    "strict_ms",
                )
            ],
            "Время " + code,
        )
        c.require(
            [z["field"] for z in r["support"]] == list(c.FIELDS)
            and r["obs"] == "".join(z["state"] for z in r["support"]),
            "Карта " + code,
        )
        for z in r["support"]:
            c.require(
                z["state"] in c.VIS
                and (
                    z["state"] != "E"
                    or z["spans"]
                    and all(e["both"] for e in z["spans"])
                ),
                "Открытая опора " + code,
            )
            for e in z["spans"]:
                c.require(
                    c.contained(e["span"], windows)
                    and c.contained(e["span"], [r["bounds"][e["part"] - 1]]),
                    "Разрыв " + code,
                )
        level, reasons = c.assess(
            r, r["scope"], bool(policy["comment"]), policy["speed"]
        )
        c.require(r["level"] == level and r["reason"] == reasons, "Пригодность " + code)
    c.require(
        c.strata_summary(main) == s["sh"] and c.qualification(main) == s["selection"],
        "Состав выборки",
    )
    c.require(
        c.matrix(main) == s["visibility"]
        and c.matrix([r for r in main if r["level"] == "contact"])
        == s["visibility_contact"],
        "Опоры",
    )
    c.require(
        s["by_unit"] == c.support_by_unit(main)
        and s["risks"] == c.risk_stats(main)
        and s["common_cells"] == c.comparable_cells(main),
        "Зависимости",
    )
    c.require(
        Counter(m["effect"] for r in main for m in r["masks"])
        == s["audio"]["masked_effects"],
        "Смысл масок",
    )
    return flow(main)


def check_aggregates(summary, raw):
    """Открытая проверка знаменателей без доступа к персональным материалам."""
    f = csv.DictReader(io.StringIO(raw.decode()))
    c.require(tuple(f.fieldnames) == COLUMNS, "Колонки")
    stats = {}
    for row in f:
        c.require(
            None not in row and None not in row.values(),
            "Строка не соответствует заголовку",
        )
        key = row["filter"], row["stratum"]
        c.require(key not in stats, "Повтор агрегата")
        d = {k: int(row[k]) for k in COLUMNS[2:]}
        c.require(all(n >= 0 for n in d.values()), "Отрицательный счётчик")
        c.require(
            d["duration_ms"] == d["muted_ms"] + d["without_masks_ms"]
            and d["without_masks_ms"]
            >= d["open_ms"]
            >= d["timing_ms"]
            >= d["strict_ms"],
            "Время",
        )
        c.require(
            d["records"]
            >= d["episodes"]
            >= d["linked_sets"]
            >= d["shared_buyer_scenario"]
            and d["all_seller_turns"] >= d["whole_seller_turns"]
            and d["open_seller_ms"] <= d["all_seller_ms"],
            "Связи и покрытие",
        )
        stats[key] = d
    c.require(
        set(summary["sh"]) == {"total", "sell", "probe", "main", "reserve"}
        and set(stats)
        == {
            (rule, g)
            for rule in (*summary["selection"], *(k + "_visible" for k in c.FIELDS))
            for g in summary["sh"]
        },
        "Состав сводки",
    )
    pop = summary["sh"]["total"]
    audio = summary["audio"]
    c.require(
        pop["contacts"] == sum(summary["risks"]["components"]["episode"])
        and all(
            sum(sizes) == pop["contacts"]
            for sizes in summary["risks"]["components"].values()
        )
        and pop["duration_ms"] == audio["copy_reviewed_ms"]
        and pop["duration_ms"] * 16 == audio["copy_samples"]
        and pop["blocked_ms"] * 16 == audio["muted_samples"]
        and audio["muted_samples"] + audio["unmuted_samples"] == audio["copy_samples"]
        and audio["nonzero_inside"] == audio["outside_diff"] == 0
        and pop["masks"]
        == sum(audio["masked_effects"].values())
        == audio["masked_spans_replayed"]
        and pop["mask_losses"]
        == sum(audio["high_losses_by_topic"].values())
        == audio["masked_effects"]["H"]
        and summary["n_rows"]
        == pop["contacts"] + summary["ib"]["pairs"] + summary["context_records"],
        "Охват исходных записей",
    )
    c.require(
        sum(summary["visibility"]["total"][k]["E"] for k in c.FIELDS)
        == summary["complete_pair_check"]["open_cells"],
        "Число опор",
    )
    for g, z in summary["sh"].items():
        n = stats["inventoried", g]["records"]
        c.require(
            n
            == z["contacts"]
            == sum(z["roles"].values())
            == sum(z["selection"].values())
            and len(z["shape"]) == 3
            and all(sum(stage.values()) == n for stage in z["shape"]),
            "Контакты и фазы",
        )
        for field, attr in (
            ("muted_ms", "blocked_ms"),
            ("whole_seller_turns", "intact_seller_turns"),
            ("all_seller_turns", "annotated_seller_turns"),
            ("all_seller_ms", "seller_ms"),
            ("open_seller_ms", "seller_open_ms"),
        ):
            c.require(stats["inventoried", g][field] == z[attr], "Покрытие речи")
        for rule, vis in (
            ("inventoried", "visibility"),
            ("contact", "visibility_contact"),
        ):
            denom = stats[rule, g]["records"]
            for field in c.FIELDS:
                frequencies = summary[vis][g][field]
                c.require(
                    set(frequencies) == set(c.VIS)
                    and all(type(x) is int and x >= 0 for x in frequencies.values())
                    and sum(frequencies.values()) == denom,
                    "Знаменатель " + field,
                )
                if rule == "contact":
                    c.require(
                        all(
                            freq <= summary["visibility"][g][field][key]
                            for key, freq in frequencies.items()
                        ),
                        "Вложенность " + field,
                    )
        if g != "total":
            for key, units in summary["by_unit"][g].items():
                band = stats[key + "_visible", g]
                c.require(
                    band["records"] == units["open"]
                    and band["episodes"] == units["episodes"]
                    and band["linked_sets"] == units["publications"]
                    and band["shared_buyer_scenario"] == units["possible_shared_buyer"]
                    and band["records"] - band["blocked_for_specific_review"]
                    == units["open_without_two_alerts"],
                    "Число групп по полю " + key,
                )
        for attr in (
            "duration_ms",
            "open_ms",
            "timing_ms",
            "strict_ms",
            "episodes",
            "videos",
        ):
            c.require(stats["inventoried", g][attr] == z[attr], "Агрегаты")
        for key in c.FIELDS:
            c.require(
                stats[key + "_visible", g]["records"]
                == summary["visibility"][g][key]["E"],
                "Доступность",
            )
        for key in summary["selection"]:
            if g == "total":
                continue
            c.require(
                stats[key, g]["records"] == summary["selection"][key][g], "Применимость"
            )
    for key, selection in summary["selection"].items():
        c.require(
            stats[key, "main"]["episodes"] == selection["groups"]
            and stats[key, "main"]["linked_sets"]
            == selection["publication_components"],
            "Зависимость контактов",
        )
    for key in {k[0] for k in stats}:
        for attr in set(COLUMNS[2:]) - {
            "episodes",
            "videos",
            "linked_sets",
            "shared_buyer_scenario",
        }:
            val = stats[key, "main"][attr]
            c.require(
                stats[key, "sell"][attr] + stats[key, "probe"][attr] == val
                and val + stats[key, "reserve"][attr] == stats[key, "total"][attr],
                "Итоги по группам",
            )
    c.require(
        len(stats) == len(summary["sh"]) * (len(summary["selection"]) + len(c.FIELDS)),
        "Лишние строки",
    )
    return len(stats)


if __name__ == "__main__":
    print(
        "Проверены открытые агрегаты",
        check_aggregates(
            json.loads(PUBLIC_FLOW.with_suffix(".json").read_bytes()),
            PUBLIC_FLOW.read_bytes(),
        ),
    )
