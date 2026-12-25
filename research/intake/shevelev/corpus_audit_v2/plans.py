"""Гипотетические слоты. Без людей, назначений, прогнозов, баллов и прав.

Время в расчёте всегда в целых мс. Перебор разных наборов отделён от
минимизации наибольшей нагрузки для фиксированного набора.
"""

from bisect import bisect_left, bisect_right
from collections import Counter
from functools import lru_cache
from itertools import combinations

from ..corpus_audit.core import FIELDS, require

CAL = ("T00", "T01")
OTHER = ("T15", "T19")
HOLD = {"T04", "T05"}
WINDOW = ("T07",)
HUMANS = (4, 5, 6)
BUDGET = 30 * 60000
BRIEF = 120000
FREE = (0, 1, 3, 4, 5, 7)  # без K3, K7 и финальной позиции
KEYS = (
    "code",
    "group",
    "layer",
    "order",
    "level",
    "duration_ms",
    "industry",
    "duration_bin",
    "obs",
    "wav_sha256",
)
VERSION = "owner-derived-1"
RUBRIC = "1.1"


def narrow(main):
    """На вход отбора попадает только техническое описание. Любые метки игнорируются."""
    use = [
        r
        for r in main
        if r["layer"] in ("sell", "probe")
        and r["level"] == "contact"
        and r["code"] not in HOLD | {"T39"}
    ]
    require(len(use) == 18 and len({r["group"] for r in use}) == 18, "Пул контактов")
    return {r["code"]: {k: r[k] for k in KEYS} for r in use}


def diversity(rows):
    # Не использовать аудиокоды портала, исход или ожидаемые оценки.
    def coverage(by):
        return len({(r[by], i) for r in rows for i in FREE if r["obs"][i] == "E"})

    return {
        "sectors": len({r["industry"] for r in rows}),
        "layer_K": coverage("layer"),
        "sector_K": coverage("industry"),
        "profiles": len({tuple(r["obs"][i] == "E" for i in FREE) for r in rows}),
        "cells": len({(r["layer"], r["duration_bin"]) for r in rows}),
        "E56": sum(r["obs"][4:6].count("E") for r in rows),
        "E_free": sum(r["obs"][i] == "E" for r in rows for i in FREE),
    }


def select(pool, n, k):
    total = n * k // 2
    must = set(CAL + OTHER + WINDOW)
    # Средний лимит для отбора, точный максимум проверяется позже.
    # Четыре формы оставляют место даже при 3 мин на форму.
    choices = []
    for extra in combinations(sorted(set(pool) - must), total - len(must)):
        ids = tuple(sorted(must.union(extra)))
        rows = [pool[t] for t in ids]
        if sum(r["layer"] == "sell" for r in rows) != (total + 1) // 2:
            continue
        ms = sum(r["duration_ms"] for r in rows)
        if 2 * ms > n * (800000 if k == 6 else 520000):
            continue
        key = (*[-v for v in diversity(rows).values()], ms, ids)
        choices.append(key)
    require(choices, "Нет состава в рамках бюджета")
    return min(choices)[-1], len(choices)


@lru_cache(maxsize=32)
def ring(n, durations_and_layers, cal=CAL):
    """Точное решение минимакса в классе колец с блоками равной мощности.

    Каждое ребро получает m=k/2 разных контактов. Вершина получает два
    смежных блока. Нижняя граница суммы соседей при верхней границе cap
    следует из суммы нагрузок. На чётном кольце используем также сумму
    через одну вершину, в точности равную длительности набора.
    """
    ids = tuple(t for t, _, _ in durations_and_layers)
    size = len(ids)
    m = size // n
    require(
        n in HUMANS
        and size == m * n
        and m in (2, 3)
        and len(set(ids)) == size
        and len(set(cal)) == len(cal) == 2
        and set(cal) <= set(ids),
        "Размер кольца",
    )
    time = {t: d for t, d, _ in durations_and_layers}
    layer = {t: s for t, _, s in durations_and_layers}
    require(
        all(type(d) is int and d > 0 and d % 10 == 0 for d in time.values()),
        "Шкала длительностей",
    )
    total = sum(time.values())
    bit = {t: 1 << i for i, t in enumerate(ids)}
    everything = (1 << size) - 1

    def entry(block):
        return (
            sum(time[t] for t in block),
            sum(layer[t] for t in block),
            sum(bit[t] for t in block),
            block,
        )

    rest = sorted(set(ids) - set(cal))
    first = sorted(entry(cal + t) for t in combinations(rest, m - 2))
    blocks = sorted(entry(t) for t in combinations(rest, m))
    by_mask = {b[2]: b for b in blocks}
    times = [b[0] for b in blocks]
    start = (2 * total + n * 10 - 1) // (10 * n) * 10

    def search(cap):
        best = None
        lo = total - (n // 2 - 1) * cap if n % 2 == 0 else 2 * total - (n - 1) * cap

        def links(b, c):
            return lo <= b[0] + c[0] <= cap and abs(b[1] + c[1] - m) <= 1

        # Списки возможных соседей без конфликта слоёв и длительности.
        @lru_cache(None)
        def candidates(b):
            start = bisect_left(times, lo - b[0])
            end = bisect_right(times, cap - b[0])
            return tuple(
                c
                for c in blocks[start:end]
                if not b[2] & c[2] and abs(b[1] + c[1] - m) <= 1
            )

        def extend(chain, mask):
            nonlocal best
            if len(chain) == n - 1:
                b = by_mask.get(everything ^ mask)
                if (
                    b is None
                    or chain[1][2] > b[2]
                    or not links(chain[-1], b)
                    or not links(b, chain[0])
                ):
                    return
                cycle = (*chain, b)
                ts = [c[0] + cycle[i - 1][0] for i, c in enumerate(cycle)]
                key = (
                    max(ts),
                    max(ts) - min(ts),
                    sum(abs(c[1] + cycle[i - 1][1] - m) for i, c in enumerate(cycle)),
                    tuple(c[3] for c in cycle),
                )
                if best is None or key < best:
                    best = key
                return
            for b in candidates(chain[-1]):
                if not mask & b[2]:
                    extend((*chain, b), mask | b[2])

        for a in first:
            extend((a,), a[2])
        return best

    # В первой непустой полосе перебраны ВСЕ решения до cap включительно.
    # Минимум точный, даже если шаг превышает гранулярность 10 мс.
    step = 500
    while start <= total + step:
        answer = search(start)
        if answer:
            return answer[-1]
        start += step
        step = min(5000, step * 2)
    raise ValueError("Кольцо не найдено")


def allocate(lookup, ids, n, cal=CAL):
    info = tuple(
        (t, lookup[t]["duration_ms"], int(lookup[t]["layer"] == "sell"))
        for t in sorted(ids)
    )
    cycle = ring(n, info, cal)
    return {
        f"E{i + 1}": list((c + cycle[i - 1]) if i != 1 else (cycle[0] + c))
        for i, c in enumerate(cycle)
    }


def estimate(ms, k, per=2, replay=20, brief=BRIEF):
    """Включая полное 1×, добавочную долю прослушивания, заполнение и инструктаж."""
    require(
        per >= 0 and 0 <= replay <= 100 and brief >= 0 and ms * replay % 100 == 0,
        "Параметры",
    )
    return ms + ms * replay // 100 + k * per * 60000 + brief


def measures(rows):
    require(
        len({r["code"] for r in rows}) == len(rows), "Повтор контакта в знаменателе"
    )
    fields = {f: sum(r["obs"][i] == "E" for r in rows) for i, f in enumerate(FIELDS)}
    return {
        "count": len(rows),
        "audio_ms": sum(r["duration_ms"] for r in rows),
        "episodes": len({r["group"] for r in rows}),
        "E": sum(fields[k] for k in FIELDS[:-1]),
        "fields": fields,
        "sell": sum(r["layer"] == "sell" for r in rows),
        "diversity": diversity(rows),
    }


def summarise(lookup, slots, n, k, cal=CAL, role=OTHER, source=None, partial=None):
    """Независимый пересчёт по фактическим строкам закрытой таблицы."""
    require(
        n in HUMANS and k in (4, 6) and set(slots) == {f"E{i + 1}" for i in range(n)},
        "Неверные слоты",
    )
    require(
        len(set(cal)) == len(cal) == len(set(role)) == len(role) == 2,
        "Длина калибровки",
    )
    people = []
    pairs = {}
    for name, ids in sorted(slots.items()):
        require(len(set(ids)) == len(ids) == k, "Повтор или длина блока")
        if name in ("E1", "E2"):
            require(tuple(ids[:2]) == cal, "Калибровка проводится первой")
        for t in ids:
            require(t in lookup and t not in HOLD, "Неизвестный или удержанный контакт")
            r = lookup[t]
            require(
                r["layer"] in ("sell", "probe")
                and (
                    r["level"] == "contact" or (r["level"] == "part" and t == partial)
                ),
                "Неосновная строка",
            )
            require(len(r["wav_sha256"]) == 64, "Нет версии WAV")
            pairs.setdefault(t, []).append(name)
        sell = sum(lookup[t]["layer"] == "sell" for t in ids)
        require(abs(sell - k // 2) <= 1, "Перекос слоёв в слоте")
        ms = sum(lookup[t]["duration_ms"] for t in ids)
        count = sum(t in cal for t in ids)
        longest = max(lookup[t]["duration_ms"] for t in ids)
        people.append(
            {
                "slot": name,
                "ids": ids,
                "forms": k,
                "audio_ms": ms,
                "sell": sell,
                "probe": k - sell,
                "calibration_forms": count,
                "other_forms": k - count,
                "calibration_audio_ms": sum(
                    lookup[t]["duration_ms"] for t in ids if t in cal
                ),
                "plus_minutes_no_brief_ms": [
                    estimate(ms, k, x, 0, 0) for x in (1, 2, 3)
                ],
                "one_longest_replay_ms": estimate(ms, k, 2, 0) + longest,
                "central_ms": estimate(ms, k),
                "limit_per_form_ms": (BUDGET - BRIEF - ms * 12 // 10) // k,
                "sensitivity": [
                    {"replay_pct": p, "form_min": m, "total_ms": estimate(ms, k, m, p)}
                    for p in (0, 20, 50)
                    for m in (1, 2, 3)
                ],
            }
        )
    require(
        all(len(set(p)) == len(p) == 2 for p in pairs.values())
        and all(pairs.get(t) == ["E1", "E2"] for t in cal),
        "Не две разные персоны",
    )
    require(
        all(lookup[t]["layer"] == "sell" for t in cal)
        and all(t in pairs and lookup[t]["layer"] == "probe" for t in role),
        "Роли пилота",
    )
    ids = sorted(pairs)
    rows = [lookup[t] for t in ids]
    require(len({r["wav_sha256"] for r in rows}) == len(rows), "Дубль WAV")
    scope = measures(rows)
    require(
        scope["episodes"] == scope["count"] == n * k // 2
        and scope["sell"] == (len(ids) + 1) // 2,
        "Эпизоды или слои",
    )
    other = measures([r for r in rows if r["code"] not in cal])
    times = [p["audio_ms"] for p in people]
    require(
        sum(times) == 2 * scope["audio_ms"]
        and sum(x["calibration_forms"] for x in people) == 4
        and sum(x["other_forms"] for x in people) == 2 * other["count"]
        and other["count"] == scope["count"] - 2,
        "Двойной учёт",
    )
    if source is not None:
        by = {p["slot"]: p for p in source["slots"]}
        require(
            len(by) == len(source["slots"]) == n
            and all(
                by[x["slot"]]["sell"] == x["sell"]
                and by[x["slot"]]["audio_cs"] * 10 == x["audio_ms"]
                for x in people
            ),
            "Архив. Ошибка слота",
        )
        expect = {
            "contacts": len(rows),
            "calibration": 2,
            "other": len(rows) - 2,
            "audio_cs": scope["audio_ms"] // 10,
            "max_audio_cs": max(times) // 10,
            "min_audio_cs": min(times) // 10,
        }
        require(
            all(source[key] == value for key, value in expect.items()),
            "Архив. Итоговое время",
        )
    g = Counter(tuple(p) for p in pairs.values())
    require(len(g) == n and set(g.values()) == {k // 2}, "Блоки пар")
    graph = {"E1"}
    for _ in range(n):
        for edge in g:
            if graph.intersection(edge):
                graph.update(edge)
    require(len(graph) == n, "Изолированная часть кольца")
    return {
        "people": n,
        "block": k,
        "mode": "simulation_only",
        "qc": VERSION,
        "rubric": RUBRIC,
        "ids": ids,
        "slots": people,
        "calibration": list(cal),
        "role_check": list(role),
        "partial": partial,
        "pairs": [
            {
                "pair": list(edge),
                "ids": sorted(t for t, p in pairs.items() if tuple(p) == edge),
                "other_count": sum(
                    t not in cal for t, p in pairs.items() if tuple(p) == edge
                ),
            }
            for edge in sorted(g)
        ],
        "all": scope,
        "other": other,
        "forms": n * k,
        "other_forms": n * k - 4,
        "team_audio_ms": sum(times),
        "max_audio_ms": max(times),
        "min_audio_ms": min(times),
        "lower_ms": (sum(times) + n - 1) // n,
        "brief_each_ms": BRIEF,
        "central_max_ms": max(p["central_ms"] for p in people),
        "central_total_ms": sum(p["central_ms"] for p in people),
        "margin_ms": BUDGET - max(p["central_ms"] for p in people),
        "sensitivity": [
            {
                "replay_pct": p,
                "form_min": m,
                "team_ms": sum(estimate(t, k, m, p) for t in times),
                "max_ms": estimate(max(times), k, m, p),
            }
            for p in (0, 20, 50)
            for m in (1, 2, 3)
        ],
    }


def scenario(main, examples):
    lookup = {r["code"]: r for r in main}
    pool = narrow(main)
    supplied = examples["plans"]
    require(
        len(supplied) == 6
        and {(p["people"], p["block"]) for p in supplied}
        == {(n, k) for k in (4, 6) for n in HUMANS},
        "Ожидаются 6 примеров",
    )
    plans = {}
    for old in supplied:
        n, k = old["people"], old["block"]
        a = summarise(
            lookup, {p["slot"]: p["ids"] for p in old["slots"]}, n, k, source=old
        )
        ids, tried = select(pool, n, k)
        new = summarise(pool, allocate(pool, ids, n), n, k)
        new.update(
            feasible_subsets=tried,
            removed=sorted(set(a["ids"]) - set(ids)),
            added=sorted(set(ids) - set(a["ids"])),
        )
        plans[f"input-{n}x{k}"] = a
        plans[f"v2-{n}x{k}"] = new
    ref = plans["v2-6x6"]
    # Только ДО старта. Калибровку можно заменить основной того же слоя,
    # при потере контакта сокращение объёма предпочтительнее подмены слоя.
    fallback = {"T00": "T25", "T01": "T12", "T07": "T25", "T15": "T28", "T19": "T42"}
    for omit, sub in fallback.items():
        small = plans["v2-6x4"]
        # Если выбранная замена уже в коротком составе, её место
        # освобождается другой записью основного пула.
        fill = "T25" if omit == "T01" else sub
        require(
            omit in small["ids"]
            and fill not in small["ids"]
            and sub in pool
            and pool[sub]["layer"] == pool[omit]["layer"] == pool[fill]["layer"],
            "Резерв",
        )
        ids = sorted((set(small["ids"]) - {omit}) | {fill})
        cal = tuple(sub if t == omit else t for t in CAL)
        role = tuple(sub if t == omit else t for t in OTHER)
        alt = summarise(pool, allocate(pool, ids, 6, cal), 6, 4, cal, role)
        alt.update(omit=omit, substitute=sub, fill=fill)
        plans["without-" + omit] = alt
    # Вариант без поздних звонков. Один частичный явно выделен вне основной страты.
    pure = sorted((set(ref["ids"]) - {"T23"}) | {"T43"})
    alt = summarise(lookup, allocate(lookup, pure, 6), 6, 6, partial="T43")
    alt["only_contact"] = measures([lookup[t] for t in pure if t != "T43"])
    plans["no-later-contacts"] = alt
    # Альтернатива без последующих и без частичных.
    ids = sorted((set(plans["v2-6x4"]["ids"]) - {"T23"}) | {"T25"})
    plans["no-later-short"] = summarise(pool, allocate(pool, ids, 6), 6, 4)
    for p in plans.values():
        p["wav"] = {t: lookup[t]["wav_sha256"] for t in p["ids"]}
    return plans
