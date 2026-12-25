"""Границы наблюдения, проверка опор и воспроизводимый отбор S2. Единица времени — мс."""

import itertools
import re
from collections import Counter

VERSION = "s2-corpus-audit-1"
BASE_COMMIT = "3d042b5005570b9e59f4a51cb8996afedba90988"
FIELDS = tuple(f"K{i}" for i in range(1, 9)) + ("finish",)
GROUPS = {
    "sell": "Автор продаёт",
    "probe": "Проверочная покупка",
    "reserve": "Другие SH",
    "context": "Справочный SH",
    "tech": "InfoBay",
}
LEVELS = {
    "contact": "Разбор контакта",
    "part": "Отдельные аспекты",
    "service": "Служебное",
    "hold": "Отложить",
    "context": "Только контекст",
    "technical": "Технабор",
}
VIS = {
    "E": "Есть открытая опора",
    "P": "Частично",
    "L": "Потеря при закрытии",
    "U": "Недостаточно исходных данных",
    "N": "Повод не выделен",
    "X": "Нет обмена о продаже",
}
SHAPE = {
    "F": "Видно",
    "P": "Частично",
    "U": "Не установлено",
    "L": "Скрыто",
    "X": "Нет обмена",
}
FORM = {
    "sale": "Предложение",
    "consult": "Консультация",
    "routing": "Выход на адресата",
    "brief": "Узкий вопрос",
    "followup": "Повторный контакт",
    "fragment": "Фрагмент",
    "service": "Служебное соединение",
    "context": "Контекст",
}
# Совпадение строки происхождения обязательно. Не выводить роль из названия файла или канала.
ORIGINS = {
    "исходящие звонки автора в компании": "sell",
    "исходящие звонки автора от своей пекарни": "sell",
    "проверочная покупка": "probe",
    "обращение, организованное для разбора": "reserve",
    "входящий Олегу звонок во время съёмки": "reserve",
    "представлено автором как клиентский разговор": "reserve",
    "звонок менеджера в действующем отделе продаж": "reserve",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def valid(span, end):
    return (
        isinstance(span, (list, tuple))
        and len(span) == 2
        and all(type(x) is int for x in span)
        and 0 <= span[0] < span[1] <= end
    )


def merge(spans):
    out = []
    for a, b in sorted(spans):
        require(type(a) is int and type(b) is int and 0 <= a < b, "Неверный интервал")
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def length(spans):
    return sum(b - a for a, b in merge(spans))


def intersects(s, t):
    return s[0] < t[1] and t[0] < s[1]


def contained(s, intervals):
    return any(a <= s[0] < s[1] <= b for a, b in intervals)


def without(spans, blocked):
    """Не склеивать смежные монтажные части на выходе."""
    result = []
    blocks = merge(blocked)
    for a, b in spans:
        for x, y in blocks:
            if x >= b:
                break
            if x > a:
                result.append([a, x])
            a = max(a, y)
        if b > a:
            result.append([a, b])
    return result


def partition(bounds, masks, extra):
    require(
        bounds
        and bounds[0][0] == 0
        and all(a[1] == b[0] for a, b in itertools.pairwise(bounds)),
        "Порядок частей",
    )
    end = bounds[-1][1]
    require(all(valid(s, end) for s in bounds + masks + extra), "Границы")
    require(masks == merge(masks), "Маски должны быть объединены")
    windows = without(bounds, masks + extra)
    require(length(windows) + length(masks + extra) == end, "Баланс времени")
    return windows


def layer(meta):
    if meta["kind"] == "context":
        return "context"
    require(meta["origin"] in ORIGINS, "Неизвестный тип происхождения")
    g = ORIGINS[meta["origin"]]
    require(
        (meta["seller_id"] == "SH-presenter") == (g == "sell"),
        "Роль не согласуется с манифестом",
    )
    return g


def visible_voice(turn):
    return (
        turn["speaker"] != "U"
        and bool(turn["norm"])
        and turn.get("layer") != "editorial_comment"
    )


def voiced(turn):
    return [turn["start"], turn["end"]]


def roles(turns):
    return sorted(
        {t["speaker"] for t in turns if visible_voice(t) and t["role"] == "seller"}
    )


def assess(note, scope, editorial=False, speed=False):
    """Только наблюдаемость. Выпуск, законность и оценки не следуют из этих условий."""
    obs = note["obs"]
    form = note["form"]
    if form == "context":
        return "context", ["Справочный фрагмент"]
    if form == "service":
        return "service", ["Нет самостоятельного обмена по предложению"]
    if note["role_in_copy"] in ("unknown", "source_only"):
        return "hold", ["В копии нельзя надёжно выбрать сторону предложения"]
    reasons = []
    if form == "routing":
        reasons.append("Доступ к собеседнику, без разбора предложения")
    if form == "brief":
        reasons.append("Узкая справка по одному параметру")
    if form == "fragment" or scope != "published":
        reasons.append("Фрагмент публикации")
    if editorial:
        reasons.append("Слышна подсказка автора")
    if speed:
        reasons.append("Нарушена временная шкала")
    if any(k not in "FP" for k in note["shape"]):
        reasons.append("Отсутствует часть траектории")
    if obs[-1] not in "EP":
        reasons.append("Позиция в финале не восстанавливается")
    if obs[7] not in "EP":
        reasons.append("Не видно завершения со стороны продавца")
    if obs[2] != "E" or obs[6] != "E":
        reasons.append("Ограничена реакция или слышимость продавца")
    if not any(obs[i] == "E" for i in (1, 3, 4, 5)):
        reasons.append("Нет целого обмена о задаче, условиях, ценности или препятствии")
    return (
        ("part", reasons)
        if reasons
        else ("contact", ["Различимы роль, ход и хотя бы часть финала"])
    )


def validate_note(note, r, windows):
    code = r["code"]
    require(
        note["code"] == code
        and note["form"] in FORM
        and note["role_in_copy"] in {"clear", "source_only", "unknown", "service"},
        "Сторона " + code,
    )
    require(
        re.fullmatch("[FPLUX]{3}", note["shape"])
        and re.fullmatch("[EPLUNX]{9}", note["obs"]),
        "Формат видимости " + code,
    )
    require(
        note["role_in_copy"] != "clear"
        or (note["role"] != "?" and roles(r["turns"]) == [note["role"]]),
        "Конфликт роли " + code,
    )
    require(
        note["role_in_copy"] == "clear" or "E" not in note["obs"],
        "Нельзя считать опору без установленной стороны " + code,
    )
    require(
        (note["form"] == "service")
        == (note["obs"] == "X" * 9)
        == (note["role_in_copy"] == "service"),
        "Служебный статус " + code,
    )
    require(
        note["form"] != "context" and note["heard"] and note["loss"],
        "Причина решения " + code,
    )
    end = r["bounds"][-1][1]
    verified = set()
    for e in note["evidence"]:
        a = e["span"]
        require(
            valid(a, end) and contained(a, windows),
            "Пропуск, склейка или граница " + code,
        )
        require(
            re.fullmatch("[1-9]+", e["keys"]) and len(set(e["keys"])) == len(e["keys"]),
            "Номера опор " + code,
        )
        speakers = {
            t["speaker"]
            for t in r["turns"]
            if visible_voice(t) and intersects(a, voiced(t))
        }
        if note["role"] in speakers and len(speakers) > 1:
            # Консервативная опора для E. Не определяет, достаточно ли данных для оценки.
            verified.update(int(k) for k in e["keys"])
    for i, v in enumerate(note["obs"], 1):
        require(v != "E" or i in verified, f"{code} нет открытой опоры {i}")
    require(
        "L" not in note["obs"] + note["shape"] or r["masks"], "Потеря без маски " + code
    )
    require(note["shape"][0] not in "ULX" or note["obs"][0] != "E", "Начало " + code)
    require(
        note["shape"][2] not in "ULX" or "E" not in note["obs"][7:], "Финал " + code
    )


def turn_coverage(r, target, windows):
    """Объединение речевых интервалов, включая частично закрытые. Это не VAD."""
    speech = sorted(
        (t for t in r["turns"] if visible_voice(t)), key=lambda t: (t["start"], t["n"])
    )
    whole = [t for t in speech if contained(voiced(t), windows)]
    result = {
        "annotated_voices": len({t["speaker"] for t in speech}),
        "whole_turns": len(whole),
        "speech_turns": len(speech),
        "first_whole_voice": whole[0]["speaker"] if whole else None,
        "previous_sellers": roles(speech),
    }
    for key, ts in (
        ("speech", speech),
        ("seller", [t for t in speech if t["speaker"] == target]),
    ):
        source = merge(voiced(t) for t in ts)
        visible = without(source, without(r["bounds"], windows))
        result[key + "_ms"] = length(source) if ts else None
        result[key + "_open_ms"] = length(visible) if ts else None
    ts = [t for t in speech if t["speaker"] == target]
    result["seller_turns"] = len(ts) if ts else None
    result["seller_whole"] = sum(t["speaker"] == target for t in whole) if ts else None
    result["first_matches"] = (
        (target == whole[0]["speaker"]) if ts and whole and target != "?" else None
    )
    return result


def profile(rows):
    """Не складывать количество групп после фильтрации."""
    return {
        "contacts": len(rows),
        "episodes": len({r["group"] for r in rows}),
        "videos": len({r["video"] for r in rows}),
        "duration_ms": sum(r["duration_ms"] for r in rows),
        "blocked_ms": sum(r["muted_ms"] for r in rows),
        "open_ms": sum(r["open_ms"] for r in rows),
        "timing_ms": sum(r["timing_ms"] for r in rows),
    }


def coverage(rows):
    return {
        name: {k: dict(Counter(r["obs"][i] for r in rows)).get(k, 0) for k in VIS}
        for i, name in enumerate(FIELDS)
    }


def components(rows, keys, shared=()):
    """Связи по всем контактам, включая удалённые из анализа мосты."""
    groups = {r["code"]: {r["code"]} for r in rows}
    graph = {}
    for row in rows:
        for key in keys:
            if row.get(key):
                graph.setdefault((key, row[key]), set()).add(row["code"])
        if row["layer"] in shared or (
            row.get("author_link") and "documented" in shared
        ):
            graph.setdefault(("actor", "cross_role"), set()).add(row["code"])
    for edge in graph.values():
        merged = set().union(*(groups[i] for i in edge))
        for code in merged:
            groups[code] = merged
    return {code: min(items) for code, items in groups.items()}


def group_sensitivity(rows):
    def size(keys, shared=()):
        graph = components(rows, keys, shared)
        return sorted(Counter(graph.values()).values(), reverse=True)

    base = ["group", "campaign", "seller_id", "video"]
    return {
        "episode": size(["group"]),
        "with_campaign": size(["group", "campaign"]),
        "known_seller": size(base[:-1]),
        "with_video": size(base),
        "explicit_buyer_links": size(base, ("sell", "documented")),
        "possible_shared_buyer": size(base, ("sell", "probe", "documented")),
        "shared_publication_host": size([], ("sell", "probe", "reserve")),
    }


def risk_stats(rows):
    source_rows = [r for r in rows if r["layer"] in ("sell", "probe")]

    def by(k):
        values = {r[k] for r in source_rows}
        return {
            x: dict(Counter(r["layer"] for r in source_rows if r[k] == x))
            for x in sorted(values)
        }

    def both(k):
        return sum(len(v) > 1 for v in by(k).values())

    return {
        "overlap": {
            k: both(k)
            for k in ("video", "industry", "direction", "duration_bin", "mask_bin")
        },
        "strata": {
            k: by(k) for k in ("direction", "industry", "duration_bin", "mask_bin")
        },
        "components": group_sensitivity(rows),
        "first_open_wrong": sum(r["first_matches"] is False for r in rows),
        "first_open_available": sum(r["first_matches"] is not None for r in rows),
    }


EFFECT = {
    "D": "Деталь, краткий отклик или идентификатор",
    "R": "Частично восполнимо или повторяется",
    "H": "Потерян значимый элемент обмена",
    "U": "Уже неясно в публикации",
}
TOPIC = {
    "start": "Вход в контакт",
    "id": "Идентификация",
    "route": "Соединение",
    "need": "Условия клиента",
    "offer": "Предложение",
    "argument": "Довод или сравнение",
    "objection": "Препятствие",
    "reaction": "Реакция",
    "end": "Завершение",
    "noise": "Помеха",
}
TARGET = {
    "clear": "Различим",
    "source_only": "Только в источнике",
    "unknown": "Не установлен",
    "service": "Нет предложения",
}
RISKS = {
    "quasi": "Косвенные сведения",
    "location": "Узнаваемая привязка",
    "background": "Посторонний голос",
    "comment": "Совет зрителю",
    "overlap": "Наложение",
    "speed": "Скорость",
}
TITLES = (
    "Контакт",
    "Потребности",
    "Слушание",
    "Предложение",
    "Ценность",
    "Возражение",
    "Ясность речи",
    "Завершение",
    "Финальная позиция",
)
EDGE_STATES = {
    "context": "Контекст",
    "no_interval": "Нет края",
    "low_signal": "Слабый сигнал",
    "no_voice_anchor": "Без опоры",
    "partial_turn": "Часть реплики",
    "short": "Короткий край",
}


def annotate_evidence(note, r, windows):
    """Игнорируем опоры из первой записи, для которых финальное решение N, X, L или U."""
    out = []
    for index, field in enumerate(FIELDS):
        state = note["obs"][index]
        spans = []
        for e in note["evidence"]:
            if str(index + 1) not in e["keys"] or state not in "EP":
                continue
            span = e["span"]
            involved = [
                t
                for t in r["turns"]
                if visible_voice(t) and intersects(span, voiced(t))
            ]
            speakers = {t["speaker"] for t in involved}
            pair = note["role"] in speakers and len(speakers) > 1
            if state == "E" and not pair:
                continue
            intact = {t["speaker"] for t in involved if contained(voiced(t), windows)}
            spans.append(
                {
                    "span": span,
                    "part": next(
                        j for j, p in enumerate(r["bounds"], 1) if contained(span, [p])
                    ),
                    "both": pair,
                    "whole_on_both": note["role"] in intact and len(intact) > 1,
                }
            )
        require(state != "E" or spans, "Нет опоры для E")
        out.append({"field": field, "state": state, "spans": spans})
    return out


def time_policies(r, flags):
    """Окна смыслового чтения, верхний предел для событий и более строгий анализ чувствительности."""
    bounds, masks = r["bounds"], r["masks"]
    extra = r["analysis"]["exclude_intervals"]
    baseline = partition(bounds, masks, extra) if not r["excluded"] else []
    comments = [v[1:3] for v in flags if v[0] == "comment"]
    require(all(contained(x, comments) for x in extra), "Потеряно исключение вставки")
    open_windows = partition(bounds, masks, extra + comments)
    speed = r["excluded"] or any(v[0] == "speed" for v in flags)
    timing = [] if speed else open_windows
    # Предохранительный вариант. Не интерпретировать все флаги music как запрет на смысловой разбор.
    caution = [
        voiced(t) for t in r["turns"] if set(t["flags"]) & {"music", "edit", "unclear"}
    ]
    caution.extend(v[1:3] for v in flags if v[0] == "background")
    strict = without(timing, caution)
    return {
        "previous_ms": length(baseline),
        "speed": speed,
        "open_windows": open_windows,
        "timing": timing,
        "strict": strict,
        "comment": merge(comments),
        "caution": merge(caution),
    }


def overlap_ms(spans, mask):
    return length(
        [
            [max(a, mask[0]), min(b, mask[1])]
            for a, b in spans
            if intersects([a, b], mask)
        ]
    )


def describe_mask(r, edge, effect, proposal, target):
    m = edge["mask"]
    require(
        m == effect["span"]
        and effect["effect"] in EFFECT
        and effect["topic"] in TOPIC
        and effect["why"],
        "Карта потерянного смысла",
    )
    hits = [
        h
        for h in r["findings"]
        if not h["located_elsewhere"] and intersects(h["span"], m)
    ]
    require(merge(h["span"] for h in hits) == [m], "Маска расходится с причинами")
    turns = [t for t in r["turns"] if visible_voice(t)]
    covered = overlap_ms([voiced(t) for t in turns], m)
    seller = (
        overlap_ms([voiced(t) for t in turns if t["speaker"] == target], m)
        if target
        else None
    )
    before, after = edge["before"], edge["after"]
    require(before["state"] in EDGE_STATES and after["state"] in EDGE_STATES, "Край")
    require(
        before["available"][1] == m[0] and after["available"][0] == m[1],
        "Край другой маски",
    )
    return {
        **effect,
        "duration_ms": m[1] - m[0],
        "speech_ms": covered,
        "seller_ms": seller,
        "causes": dict(Counter(h["reason"] for h in hits)),
        "left": before["state"],
        "right": after["state"],
        "left_ms": before["available"][1] - before["available"][0],
        "right_ms": after["available"][1] - after["available"][0],
        "parts": [i for i, p in enumerate(r["bounds"], 1) if intersects(m, p)],
        "potential_review": [
            {"span": x[:2], "note": x[2]} for x in proposal if contained(x[:2], [m])
        ],
    }


def selections(rows):
    """Последовательные более строгие фильтры и отдельные варианты чувствительности. Никаких классов K/O."""
    whole = [r for r in rows if r["level"] == "contact"]

    def all_e(r):
        return r["obs"][:8] == "E" * 8

    versions = {
        "inventoried": rows,
        "clear": [r for r in rows if r["role_in_copy"] == "clear"],
        "meaningful": [r for r in rows if r["level"] in ("part", "contact")],
        "contact": whole,
        "visible_finish": [r for r in whole if r["obs"][-1] == "E"],
        "both_edges": [
            r for r in whole if r["obs"][-1] + r["obs"][0] + r["obs"][7] == "EEE"
        ],
        "all_skills": [r for r in whole if all_e(r)],
        "all_skills_and_finish": [r for r in whole if all_e(r) and r["obs"][-1] == "E"],
        "no_specific_holds": [r for r in whole if not r["copy_alert"]],
        "no_calibration": [r for r in whole if not r["calibration"]],
        "no_calibration_or_holds": [
            r for r in whole if not r["calibration"] and not r["copy_alert"]
        ],
        "without_development_component": [
            r for r in whole if not r["connected_to_calibration"]
        ],
        "all_singleton_episodes": [r for r in whole if r["in_group"] == 1],
        "first_published": [r for r in whole if r["order"] == 1],
        "without_high_silence": [
            r for r in whole if r["muted_ms"] * 4 < r["duration_ms"]
        ],
        "no_music_flag": [r for r in whole if not r["music_flag"]],
        "clear_product": [r for r in whole if r["obs"][3] == "E"],
        "clear_product_finish": [
            r for r in whole if r["obs"][3] == "E" and r["obs"][8] == "E"
        ],
        "both_edges_no_calibration_holds": [
            r
            for r in whole
            if r["obs"][-1] + r["obs"][0] + r["obs"][7] == "EEE"
            and not r["calibration"]
            and not r["copy_alert"]
        ],
    }
    return versions


def qualification(rows):
    result = {}
    for name, sub in selections(rows).items():
        main = [r for r in sub if r["layer"] != "reserve"]
        result[name] = {
            g: sum(r["layer"] == g for r in sub) for g in ("sell", "probe", "reserve")
        }
        result[name].update(
            main=len(main),
            groups=len({r["group"] for r in main}),
            publication_components=len({r["component"] for r in main}),
        )
    return result


def matrix(rows):
    return {
        g: coverage(
            [
                r
                for r in rows
                if g == "total"
                or r["layer"] == g
                or g == "main"
                and r["layer"] != "reserve"
            ]
        )
        for g in ("total", "sell", "probe", "main", "reserve")
    }


def graph_map(rows):
    keys = ["group", "campaign", "seller_id", "video"]
    base = components(rows, keys)
    documented = components(rows, keys, ("sell", "documented"))
    potential = components(rows, keys, ("sell", "probe", "documented"))
    prior = {base[r["code"]] for r in rows if r["calibration"]}
    for row in rows:
        code = row["code"]
        episode = sorted(
            [r for r in rows if r["group"] == row["group"]],
            key=lambda r: r["source_start_ms"],
        )
        row.update(
            component=base[code],
            documented_component=documented[code],
            hypothetical_component=potential[code],
            connected_to_calibration=base[code] in prior,
            order=[r["code"] for r in episode].index(code) + 1,
            in_group=len(episode),
            episode_order=[r["code"] for r in episode],
        )


def strata_summary(rows):
    result = {}
    for g in ("sell", "probe", "reserve", "total", "main"):
        sub = [
            r
            for r in rows
            if g == "total"
            or r["layer"] == g
            or g == "main"
            and r["layer"] != "reserve"
        ]
        result[g] = {
            **profile(sub),
            "selection": dict(Counter(r["level"] for r in sub)),
            "masks": sum(r["mask_count"] for r in sub),
            "copies_masked": sum(r["mask_count"] > 0 for r in sub),
            "mask_losses": sum(r["loss_masks"] for r in sub),
            "copies_with_losses": sum(r["loss_masks"] > 0 for r in sub),
            "roles": dict(Counter(r["role_in_copy"] for r in sub)),
            "shape": [dict(Counter(r["shape"][i] for r in sub)) for i in range(3)],
            "forms": dict(Counter(r["form"] for r in sub)),
            "annotated_seller_turns": sum(r["seller_turns"] or 0 for r in sub),
            "intact_seller_turns": sum(r["seller_whole"] or 0 for r in sub),
            "seller_ms": sum(r["seller_ms"] or 0 for r in sub),
            "seller_open_ms": sum(r["seller_open_ms"] or 0 for r in sub),
            "strict_ms": sum(r["strict_ms"] for r in sub),
            "prior_timing_ms": sum(r["previous_ms"] for r in sub),
            "recordings_with_music_flags": sum(r["music_flag"] for r in sub),
        }
    return result


def comparable_cells(rows):
    """Общие уровни факторов, независимые от экспертных ответов. Ни классификатора, ни подгонки."""
    result = {}
    for label, subset in (
        ("inventoried", rows),
        ("contact", [r for r in rows if r["level"] == "contact"]),
    ):
        layers = {"sell", "probe"}
        subset = [r for r in subset if r["layer"] in layers]
        counts = {}
        for fields in (
            ("industry",),
            ("direction",),
            ("video",),
            ("form",),
            ("duration_bin", "mask_bin"),
            ("duration_bin", "mask_bin", "direction", "industry"),
        ):
            cells = {}
            for r in subset:
                cells.setdefault(tuple(r[f] for f in fields), Counter())[
                    r["layer"]
                ] += 1
            shared = [v for v in cells.values() if set(v) == layers]
            counts["+".join(fields)] = {
                "cells": len(cells),
                "shared": len(shared),
                "rows_in_shared": sum(sum(s.values()) for s in shared),
            }
        result[label] = counts
    return result


def support_by_unit(rows):
    """Деноминаторы при нескольких уровнях зависимости. Не оценка эффективного размера выборки."""
    output = {}
    for group in ("sell", "probe", "main", "reserve"):
        sample = [
            r
            for r in rows
            if r["layer"] == group or group == "main" and r["layer"] != "reserve"
        ]
        output[group] = {}
        for i, key in enumerate(FIELDS):
            choices = [r for r in sample if r["obs"][i] == "E"]
            output[group][key] = {
                "open": len(choices),
                "episodes": len({r["group"] for r in choices}),
                "publications": len({r["component"] for r in choices}),
                "possible_shared_buyer": len(
                    {r["hypothetical_component"] for r in choices}
                ),
                "open_without_two_alerts": sum(not r["copy_alert"] for r in choices),
            }
    return output
