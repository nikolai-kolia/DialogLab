"""Знаменатели, наблюдаемость и границы использования. Ни одно поле не является ответом эксперта."""

import statistics
from collections import Counter

from ..corpus_audit import core as c
from ..corpus_audit.core import FIELDS, VIS, contained, require
from ..corpus_audit.verify import checked, read
from .evidence import AREA, ROOT
from .plans import CAL, HOLD, VERSION, measures

NOTES = "84a29c70b102b585a45948ca2f0eebf85341fab3cdbd5a460717e183df518b91"
GROUP_LABELS = {
    "all": "SH • весь реестр",
    "core": "Два слоя вместе",
    "sell": "Автор продаёт",
    "probe": "Проверочная покупка",
    "reserve": "Резерв SH",
    "contact": "Ход контакта",
    "aspects": "Отдельные аспекты",
    "service": "Служебные",
    "combined": "Ход и аспекты",
    "usable": "Ход без удержания",
    "extra": "Аспекты без удержания",
    "calibration": "Калибровка",
    "pilot": "Волна 6 × 6",
    "other": "Без калибровки",
    "short": "Короткая 6 × 4",
}
for level, label in (
    ("contact", "Ход"),
    ("aspects", "Аспекты"),
    ("pilot", "6 × 6"),
    ("other", "Остальные"),
):
    for sub, abbr in (("sell", "продаёт"), ("probe", "проверка")):
        GROUP_LABELS[level + "_" + sub] = label + " • " + abbr
STATUS = {
    "contact": "основной кандидат",
    "part": "ограниченное использование",
    "service": "контекст",
    "hold": "отложить до уточнения",
}
STATE = {
    "E": "Открытая опора",
    "P": "Неполный контекст",
    "L": "Потеря под маской",
    "U": "Недостаточно данных в источнике",
    "N": "В слышимом не выделен повод",
    "X": "Нет самостоятельного обмена о продаже",
}


def group_rows(rows, plans):
    core = [r for r in rows if r["layer"] != "reserve"]
    out = {
        "all": rows,
        "core": core,
        "reserve": [r for r in rows if r["layer"] == "reserve"],
    }
    for layer in ("sell", "probe"):
        out[layer] = [r for r in core if r["layer"] == layer]
    for name, l in (
        ("contact", "contact"),
        ("aspects", "part"),
        ("service", "service"),
    ):
        out[name] = [r for r in core if r["level"] == l]
    out["combined"] = out["contact"] + out["aspects"]
    out["usable"] = [r for r in out["contact"] if r["code"] not in HOLD]
    out["extra"] = [r for r in out["aspects"] if r["code"] not in HOLD]
    out["calibration"] = [r for r in rows if r["code"] in CAL]
    for name, key in [("pilot", "v2-6x6"), ("other", "v2-6x6"), ("short", "v2-6x4")]:
        out[name] = [
            r
            for r in rows
            if r["code"] in plans[key]["ids"]
            and (name != "other" or r["code"] not in CAL)
        ]
    for name in ("contact", "aspects", "pilot", "other"):
        for sub in ("sell", "probe"):
            out[name + "_" + sub] = [r for r in out[name] if r["layer"] == sub]
    require(set(out) == set(GROUP_LABELS), "Наборы")
    return out


def visibility(rows):
    require(
        len({r["code"] for r in rows}) == len(rows)
        and all(len(r["obs"]) == 9 and set(r["obs"]) <= set(VIS) for r in rows),
        "Код наблюдаемости",
    )
    fields = {}
    for i, k in enumerate(FIELDS):
        opened = [r for r in rows if r["obs"][i] == "E"]
        fields[k] = {s: sum(r["obs"][i] == s for r in rows) for s in VIS}
        fields[k].update(
            n=len(rows),
            E_episodes=len({r["group"] for r in opened}),
            E_components=len({r["component"] for r in opened}),
            E_possible=len({r["hypothetical_component"] for r in opened}),
        )
    total = {s: sum(fields[k][s] for k in FIELDS[:-1]) for s in VIS}
    require(
        sum(total.values()) == 8 * len(rows)
        and sum(fields["finish"][s] for s in VIS) == len(rows),
        "Знаменатели",
    )
    return {"n": len(rows), "fields": fields, "K": total, "K_n": len(rows) * 8}


def compare_baseline(groups, baseline, attached):
    require(
        [
            len(groups[k])
            for k in (
                "all",
                "core",
                "reserve",
                "contact",
                "aspects",
                "service",
                "other",
            )
        ]
        == [47, 38, 9, 20, 16, 2, 16],
        "Поток",
    )
    for key in ("contact", "aspects", "service"):
        require(
            sorted(r["code"] for r in groups[key]) == sorted(baseline[key]),
            "Набор оснований",
        )
    require(
        all(r["obs"] == "X" * 9 for r in groups["service"]), "Вычитание некорректно"
    )
    require(
        {r["code"] for r in groups["core"] if r["copy_alert"]}
        == set(baseline["hold"])
        == HOLD,
        "Состав удержаний",
    )
    require(
        all(r["obs"][2] == r["obs"][6] == "E" for r in groups["contact"]),
        "Правило контакта",
    )
    public = read(ROOT / baseline["source_aggregate"])
    vs = {k: visibility(group) for k, group in groups.items()}
    for key in FIELDS:
        main = vs["core"]["fields"][key]
        closed = vs["contact"]["fields"][key]["E"]
        additional = vs["aspects"]["fields"][key]["E"]
        require(
            [main["E"], closed, main["X"]]
            == baseline["visibility"][key]
            == [
                public["visibility"]["main"][key]["E"],
                public["visibility_contact"]["main"][key]["E"],
                public["visibility"]["main"][key]["X"],
            ]
            and additional == main["E"] - closed
            and attached[key] == {"contact": closed, "aspects": additional},
            "Различие " + key,
        )
    require(
        vs["contact"]["K"]["E"] == 118
        and vs["aspects"]["K"]["E"] == 61
        and vs["contact"]["fields"]["finish"]["E"] == 14
        and vs["aspects"]["fields"]["finish"]["E"] == 5,
        "Пересмотр версии",
    )
    return vs


def describe(rows):
    d = [x["duration_ms"] for x in rows]

    def distinct(k):
        return len({r[k] for r in rows if r[k] not in ("unknown", None)})

    def hist(k):
        return dict(sorted(Counter(r[k] for r in rows).items()))

    def total(k):
        values = [r[k] for r in rows if r[k] is not None]
        return sum(values) if values else None

    # Связи наследуются от полного реестра, в том числе через записи вне поднабора.
    return {
        "n": len(rows),
        "episodes": distinct("group"),
        "publications": distinct("video"),
        "components": distinct("component"),
        "explicit": distinct("documented_component"),
        "possible": distinct("hypothetical_component"),
        "sellers": distinct("seller_id"),
        "seller_unknown": sum(r["seller_id"] is None for r in rows),
        "client_unknown": len(rows),
        "campaigns": distinct("campaign"),
        "campaign_unknown": sum(r["campaign"] is None for r in rows),
        "directions": hist("direction"),
        "parts_count": total("parts"),
        "multipart": sum(r["parts"] > 1 for r in rows),
        "scopes": hist("scope"),
        "forms": hist("form"),
        "layers": hist("layer"),
        "industries": hist("industry"),
        "speeds": sum(r["timing_policy"]["speed"] for r in rows),
        "voices": hist("annotated_voices"),
        "positions": hist("role_in_copy"),
        "shape": [dict(Counter(r["shape"][i] for r in rows)) for i in range(3)],
        "duration_ms": sum(d),
        "min_ms": min(d),
        "median_ms": statistics.median(d),
        "max_ms": max(d),
        "masked": sum(bool(r["mask_count"]) for r in rows),
        "masks": total("mask_count"),
        "muted_ms": total("muted_ms"),
        "open_ms": total("open_ms"),
        "timing_ms": total("timing_ms"),
        "strict_ms": total("strict_ms"),
        "seller_rows": sum(r["seller_turns"] is not None for r in rows),
        "open_seller_turns": total("seller_whole"),
        "seller_turns": total("seller_turns"),
        "profile_count": len({r["obs"][:8] for r in rows}),
    }


def assemble(rows, controls, links, plans, receipts):
    checked(AREA / "interpretation.json", NOTES)
    notes = read(AREA / "interpretation.json")
    require(set(notes["exchange"]) == set(links), "Опора разбора хода")
    require(
        len(controls) == 6
        and [r["layer"] for r in controls] == ["context"] + ["tech"] * 5,
        "Контроли",
    )
    for t, r in enumerate(rows):
        code = r["code"]
        require(
            code == f"T{t:02}"
            and r["episode_order"][r["order"] - 1] == code
            and len(r["episode_order"]) == r["in_group"]
            and r["episode_order"]
            == [
                x["code"]
                for x in sorted(
                    [z for z in rows if z["group"] == r["group"]],
                    key=lambda z: z["source_start_ms"],
                )
            ],
            "Порядок " + code,
        )
        policy = r["timing_policy"]
        require(
            c.assess(r, r["scope"], bool(policy["comment"]), policy["speed"])[0]
            == r["level"],
            "Критерий отбора",
        )
        require(len(r["support"]) == len(FIELDS) == len(r["obs"]), "Опоры")
        for idx, (key, ev, s) in enumerate(
            zip(FIELDS, r["support"], r["obs"], strict=True)
        ):
            spans = ev["spans"]
            require(
                s in STATE
                and key == ev["field"]
                and s == ev["state"]
                and (bool(spans) or s != "E")
                and all(
                    contained(x["span"], policy["open_windows"])
                    and contained(x["span"], [r["bounds"][x["part"] - 1]])
                    for x in spans
                ),
                "Поле " + code + key,
            )
            proof = "обе стороны" if any(x["both"] for x in spans) else "локальная речь"
            if not spans:
                proof = "нет выделенного открытого интервала"
            ev["basis"] = f"{c.TITLES[idx]}. {STATE[s]}, {proof}."
        ex = notes["exchange"][code]
        require(
            ex["subject"] in c.SHAPE and ex["response"] in c.SHAPE, "Предмет и реакция"
        )
        profile = STATUS[r["level"]]
        if r["layer"] == "reserve":
            profile = "отложить до уточнения"
        if code in HOLD:
            profile = "отложить до уточнения"
        if code in CAL:
            plan = "калибровка"
        elif code in HOLD:
            plan = "удержать"
        elif code in plans["v2-6x6"]["ids"]:
            plan = "выбор 6×6"
        elif code == "T39":
            plan = "неясен товар"
        elif r["layer"] == "reserve":
            plan = "резерв"
        elif r["level"] == "service":
            plan = "контекст"
        else:
            plan = "вторая очередь"
        r.update(
            version=VERSION,
            analysis_version="dl-full-1",
            trace=links[code],
            exchange={**ex, "finish": r["obs"][8]},
            profile=profile,
            plan=plan,
            v2_check=receipts["notes"].get(code),
            evidence="v1_full_plus_v2_slices"
            if code in receipts["notes"]
            else "v1_full_hash_verified",
            text_use="только техническая сверка разметки"
            if r["role_in_copy"] != "clear"
            else "фрагменты после проверки ролей и дословности",
            acoustic_use="исключить естественную динамику"
            if not r["timing_ms"]
            else "без ролевого вывода"
            if r["role_in_copy"] != "clear"
            else "только проверенные окна без стыков и помех",
            semantic_use="отдельные открытые обмены"
            if r["level"] in ("contact", "part")
            else "нет основания для самостоятельной оценки",
            external_deal=None,
            rights="no_release",
            technical_qc="pending",
            allowed_expert=False,
            allowed_training=False,
        )
    for r in controls:
        r.update(
            version="dl-full-1",
            profile="контекст" if r["layer"] == "context" else "технический набор",
            observable=None,
            external_deal=None,
            rights="no_release",
            allowed_expert=False,
            allowed_training=False,
        )
    return notes["second"]


def marginal(groups, priority):
    idx = {r["code"]: r for r in groups["aspects"]}
    require(
        len(priority) == len(idx) == 16 and {x["code"] for x in priority} == set(idx),
        "Вторая очередь",
    )
    base = groups["contact"]
    recommended = groups["pilot"]

    def extra(r, other, k):
        return r[k] not in {x[k] for x in other}

    seen = list(base)
    out = []
    for i, note in enumerate(priority, 1):
        r = idx[note["code"]]
        t = r["code"]

        def ks(flag, r=r):
            return [
                k for k, s in zip(FIELDS[:-1], r["obs"][:8], strict=True) if s == flag
            ]

        add = ks("E")
        free = [k for k in add if k not in ("K3", "K7")]

        def new_cells(other, r=r, free=free):
            return [
                k
                for k in free
                if not any(
                    x["industry"] == r["industry"]
                    and x["layer"] == r["layer"]
                    and x["obs"][FIELDS.index(k)] == "E"
                    for x in other
                )
            ]

        out.append(
            dict(
                rank=i,
                **note,
                layer=r["layer"],
                episode=r["episode_order"],
                fresh_episode=extra(r, base, "group"),
                fresh_pilot=extra(r, recommended, "group"),
                fresh_sequential=extra(r, seen, "group"),
                fresh_component=extra(r, base, "component"),
                fresh_industry=extra(r, base, "industry"),
                rare=[k for k in add if k in ("K5", "K6")],
                fields=add,
                without_K37=free,
                new_vs20=new_cells(base),
                new_sequential=new_cells(seen),
                partial=ks("P"),
                finish=r["obs"][-1],
                duration_ms=r["duration_ms"],
                hold=t in HOLD,
                blocked_by_plan=t == "T24",
                industry=r["industry"],
            )
        )
        seen.append(r)
    return out


FOCUS_PIN = "8424edc849bca66dc946c07865168bbaaaf5db5cfd8677b04d6e8850ffe9220d"


def owner(lookup, proof, plans):
    checked(AREA / "owner_focus.json", FOCUS_PIN)
    items = read(AREA / "owner_focus.json")
    # Предыдущие зоны повторно не назначаем. Если проверка отложена,
    # оставляем одно напоминание на весь контакт при выборе его в волну.
    for x in proof["from_v1"]:
        t = x["code"]
        if (
            x["source"] != "copy"
            or t not in plans["v2-6x6"]["ids"]
            or any(t == y["code"] and contained(x["span"], [y["span"]]) for y in items)
        ):
            continue
        items.append(
            {
                "code": t,
                "span": x["span"],
                "when": "при выборе",
                "question": "Нет ли риска узнавания или ошибочного отнесения речи к собеседнику?",
                "impact": "При сомнении удержать. " + x["note"],
            }
        )
    for x in items:
        r = lookup[x["code"]]
        require(c.valid(x["span"], r["duration_ms"]), "Границы вопроса")
        x.update(
            version=VERSION,
            wav_sha256=r["wav_sha256"],
            basis=(
                proof["notes"][r["code"]]["observation"]
                if r["code"] in proof["notes"]
                else r["risk"]
            ),
            full_copy_ms=r["duration_ms"],
        )
    require(
        {x["code"] for x in items if x["when"] == "сейчас"} == set(CAL),
        "Объём ближайшего шага",
    )
    for i, x in enumerate(items):
        require(
            not any(
                x["code"] == y["code"] and c.intersects(x["span"], y["span"])
                for y in items[:i]
            ),
            "Повторное прослушивание",
        )
    return sorted(
        items,
        key=lambda q: (
            ("сейчас", "при выборе", "удержание").index(q["when"]),
            q["code"],
            q["span"],
        ),
    )


def incremental(groups, ranking):
    def cases(rows):
        return {
            (r["layer"], r["form"], key)
            for r in rows
            for i, key in enumerate(FIELDS[:8])
            if i not in (2, 6) and r["obs"][i] == "E"
        }

    def sizes(rows, base):
        def new(k):
            return len({r[k] for r in rows} - {r[k] for r in base})

        return dict(
            new_episodes=new("group"),
            new_publications=new("video"),
            new_components=new("component"),
            new_industries=new("industry"),
            new_form_fields=len(cases(rows) - cases(base)),
            **measures(rows),
        )

    return {
        "vs20": sizes(groups["aspects"], groups["contact"]),
        "vs20_without_hold": sizes(groups["extra"], groups["contact"]),
        "vs18": sizes(groups["aspects"], groups["pilot"]),
        "top6_vs20": sizes(
            [
                r
                for r in groups["aspects"]
                if r["code"] in {t["code"] for t in ranking[:6]}
            ],
            groups["contact"],
        ),
    }


def extension(groups):
    """Минимум времени для заданного прироста. Состав не является назначением."""
    from itertools import combinations

    base = groups["contact"]
    proposal = groups["pilot"]

    def cells(group):
        return {
            (r["layer"], r["form"], key)
            for r in group
            for i, key in enumerate(FIELDS[:8])
            if i not in (2, 6) and r["obs"][i] == "E"
        }

    want = cells(groups["extra"]) - cells(base)
    pool = [
        r
        for r in groups["extra"]
        if r["order"] == 1 and r["group"] not in {x["group"] for x in proposal}
    ]

    def gain(rows, key):
        return {r[key] for r in rows} - {r[key] for r in base}

    options = {}
    for n in (6, 7):
        feasible = []
        for batch in combinations(pool, n):
            if not (
                want <= cells(batch)
                and gain(batch, "component")
                and gain(batch, "industry")
            ):
                continue
            if n == 7 and not any(r["obs"][5] == "E" for r in batch):
                continue
            feasible.append(
                (sum(r["duration_ms"] for r in batch), [r["code"] for r in batch])
            )
        require(feasible, "Не хватает различных наблюдений")
        _, ids = min(feasible)
        options[str(n)] = {
            "ids": ids,
            "feasible": len(feasible),
            **measures([r for r in pool if r["code"] in ids]),
        }
    return {"new_cells": sorted(map(list, want)), "options": options}
