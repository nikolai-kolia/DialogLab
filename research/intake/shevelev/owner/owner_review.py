"""Versioned overlay and conservative screening. Never grant QC or research access."""

import copy
import re
from collections import Counter

import numpy as np
from owner_inputs import norm, require, server


def intersects(t, a, b):
    return t["start"] < b and a < t["end"]


def merge(pairs):
    spans = []
    for a, b in sorted(pairs):
        if spans and a <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    return spans


def apply(card, turns, evidence, rows):
    ids = evidence["targets"]
    require(ids and len(ids) == len(set(ids)), "missing or duplicate targets")
    require(
        evidence["record"] == card["code"]
        and evidence["span"] == [card["audioStart"], card["audioEnd"]]
        and set(ids) <= set(rows),
        "audition",
    )
    linked = [turns[n] for n in ids]
    require(
        all(
            t["n"] == n
            and t["part"] == card["part"]
            and intersects(t, *evidence["span"])
            for n, t in zip(ids, linked, strict=True)
        ),
        "target",
    )
    k = card["id"]
    change = "interpretation"
    uncertainty = []
    facts = {}
    if k == "Q01":
        t = linked[0]
        require(t["text"].count("[неразборчиво]") == 1, "negation anchor")
        t["text"] = t["text"].replace("[неразборчиво]", "не")
        t["norm"] = norm(t["text"])
        t["flags"] = [x for x in t["flags"] if x != "unclear"]
        facts.update(negated=True, use_as_agreed_value=False)
        change = "text"
    elif k == "Q02":
        t = linked[1]
        require(
            t["role"] == "other"
            and all(intersects(u, t["start"], t["end"]) for u in linked),
            "editorial layer",
        )
        t["layer"] = "editorial_comment"
        t["participant"] = False
        for u in linked:
            u["participation_measurable"] = False
        facts.update(
            owner_describes_turn_exchange=True,
            editorial_overlay=[t["start"], t["end"]],
            participant_interruptions=None,
        )
        change = "layer"
        uncertainty = ["separation_under_comment"]
    elif k == "Q03":
        values = re.findall(r"\d+", card["text"])
        require(len(values) == 2, "price structure")
        facts.update(
            source="owner_only",
            weekday=values[0],
            weekend=values[1],
            second_overlapped=True,
            second_independently_verified=False,
            currency=None,
        )
        uncertainty = ["second_amount", "currency"]
    elif k == "Q04":
        facts.update(question_only=True, additional_service=None, order=None)
        uncertainty = ["additional_scope", "order"]
    elif k == "Q05":
        t = linked[-1]
        require("unclear" in t["flags"] and "overlap" in t["flags"], "quantity anchor")
        t.update(text="[неразборчиво]", norm=[])
        facts.update(price_note_for_turn=ids[0], quantity=None, unit=None)
        uncertainty = ["quantity", "unit"]
        change = "text"
    elif k == "Q06":
        facts.update(weekday_only=True, action=None, agreement=None)
        uncertainty = ["action", "agreement"]
    elif k in {"Q07", "Q08", "Q09"}:
        change = "redaction"
        facts.update(require_audio_and_text=True)
    else:
        raise ValueError("Unbound")
    if change == "text":
        t["origin"] = "owner-derived-1"
    return {
        "id": k,
        "received": True,
        "keys": card["keys"],
        "code": card["code"],
        "rows": rows,
        "targets": ids,
        "applied": change,
        "interpretation": facts,
        "uncertainty": uncertainty,
        "sound": evidence,
        "human_qc": False,
        "reason": "overlay_only_preserve_M"
        if change == "interpretation"
        else "owner_with_session_replay",
    }


# Do not identify speakers through names. Search for recurrent candidate words only
# in memory. Persist finding types and positions, never the dictionary.
CAP = re.compile(
    r"(?<!^)(?<![.!?] )\b[А-ЯЁ][а-яё]{2,}\b|\b[A-ZА-ЯЁ]{2,}\b|\b[a-zA-Z]{3,}\b"
)
CUE = re.compile(
    r"\b(?:меня зовут|зовут меня|как (?:вас|тебя) (?:можно |будет )?(?:представить|зовут)|отчеств\w*|фамили\w*|улиц\w*|проспект\w*|переул\w*|проезд\w*|шоссе|корпус\w*|квартир\w*|индекс\w*|почтов\w*|собак[аи]|точка (?:ру|ком)|адрес\w*|дикту\w*|названи\w* (?:компании|фирмы)|компания|город\w*)\b|@|(?:\d\W*){5,}|(?:\b(?:ноль|восемь|один|два|три|четыре|пять|шесть|семь|девять)\b\W*){3,}",
    re.IGNORECASE,
)
CONTEXT = re.compile(r"адрес|улиц|как вас|зовут|отчеств|дикту|собак[аи]", re.IGNORECASE)
EDITOR = re.compile(
    r"тренер|коммента|ведущ|за кадром|диктор|менеджер|подписчик", re.IGNORECASE
)


def risk_words(records):
    # Capitalised entities in a sensitive context plus standalone introductions.
    words = Counter()
    for r in records:
        for t in r["turns"]:
            if "pii" in t["flags"] or CUE.search(t["text"]):
                words.update(norm(" ".join(CAP.findall(t["text"]))))
    return {
        s
        for s in words
        if len(s) >= 4
        and s
        not in {
            "это",
            "вот",
            "вам",
            "вас",
            "так",
            "если",
            "меня",
            "как",
            "что",
            "ага",
            "алло",
            "давайте",
            "скажите",
            "спасибо",
            "здравствуйте",
            "добрый",
            "хорошо",
            "подскажите",
            "понял",
            "всё",
            "все",
            "тогда",
            "можно",
            "сейчас",
            "есть",
        }
    }


def tones(raw):
    # Contiguous blocks of near-monochromatic energy, not evidence of speech.
    a = np.frombuffer(raw, dtype="<i2")
    frames = a[: len(a) // 320 * 320].reshape(-1, 320)
    spec = abs(np.fft.rfft(frames * np.hanning(320))) ** 2
    sums = spec.sum(axis=1)
    peak = np.argmax(spec, axis=1)
    idx = np.where(
        (sums > 1e8) & (peak >= 8) & (peak <= 68) & (spec.max(axis=1) > 0.48 * sums)
    )[0]
    out = []
    for i in idx.tolist():
        if out and out[-1][1] == i * 20 and abs(peak[i] - peak[i - 1]) <= 1:
            out[-1][1] += 20
        else:
            out.append([i * 20, i * 20 + 20])
    return [p for p in out if p[1] - p[0] >= 140]


def screen(r, raw, words, extra):
    hits = []
    end = len(raw) // 32

    def add(a, b, why, layer, n=None, pad=360):
        hits.append(
            {
                "span": [max(0, a - pad), min(end, b + pad)],
                "reason": why,
                "layer": layer,
                "n": n,
            }
        )

    for a, b in extra:
        add(a, b, "audition", "session", pad=0)
    for a, b in tones(raw):
        add(a, b, "tone_edge", "signal", pad=1050)
    for layer, key in [("M", "turns"), ("A", "A"), ("B", "B"), ("H", "H")]:
        for t in r[key]:
            a, b = t["start"], t["end"]
            flags = set(t.get("flags", []))
            s = t["text"]
            if "pii" in flags or "masked" in flags:
                add(
                    a,
                    b,
                    "pii" if "pii" in flags else "beep",
                    layer,
                    t["n"],
                    850 if "masked" in flags else 390,
                )
            if CUE.search(s):
                add(a, b, "cue", layer, t["n"], 530)
                if CONTEXT.search(s):
                    add(b, b + 3300, "reply", layer, t["n"], 220)
            if layer != "H" and CAP.search(s):
                add(a, b, "capital", layer, t["n"])
            if words.intersection(norm(s)):
                add(a, b, "lexical_repeat", layer, t["n"])
    # H spans are coarse. Do not expand a located mention to a whole ASR window.
    for h in hits:
        a, b = h["span"]
        h["located_elsewhere"] = h["layer"] == "H" and any(
            v["layer"] in {"A", "B", "M"}
            and v["reason"] == h["reason"]
            and v["span"][0] < b
            and a < v["span"][1]
            for v in hits
        )
    spans = merge(h["span"] for h in hits if not h["located_elsewhere"])
    return hits, spans


def screen_windows(r, spans, editorial, evidence):
    windows = []
    for w in r["windows"]:
        ts = [r["turns"][i] for i in w["rows"]]
        speech = [t for t in ts if t["speaker"] != "U" or t["norm"]]
        risks = set()
        if any(intersects(w, *p) for p in spans):
            risks.add("redaction")
        if any("masked" in t["flags"] for t in ts):
            risks.add("masked_edge")
        if any("edit" in t["flags"] for t in ts) or (
            w["start"] and w["start"] == r["bounds"][w["part"] - 1][0]
        ):
            risks.add("cut")
        if any("overlap" in t["flags"] for t in speech):
            risks.add("published_overlap")
        if any("unclear" in t["flags"] for t in speech):
            risks.add("unclear")
        if any(t["role"] == "unknown" for t in speech):
            risks.add("role")
        if any(EDITOR.search(t["text"]) for t in ts):
            risks.add("comment_cue")
        if any(t["role"] == "other" or t["speaker"] not in "ABU" for t in speech):
            risks.add("other_voice_or_role")
        if any(intersects(w, *p) for p in editorial):
            risks.add("editorial")
        heard = evidence["control"].get(w["key"])
        require(
            bool(heard) == bool(w["sample"])
            and (not heard or heard["span"] == w["listen"]),
            "control replay",
        )
        windows.append(
            {
                "key": w["key"],
                "span": [w["start"], w["end"]],
                "part": w["part"],
                "risks": sorted(risks),
                "control": heard,
                "previous": w["risks"],
                "question": w["decision"]["question"],
                "reserved": bool(w.get("reference")),
            }
        )
    return windows


def derivative(r, raw, source, items, words, evidence):
    data = {
        k: copy.deepcopy(r[k])
        for k in (
            "id",
            "code",
            "group",
            "kind",
            "sha",
            "oldsha",
            "bounds",
            "turns",
            "qc",
            "media",
            "excluded",
        )
    }
    code = r["code"]
    changes = [
        apply(c, data["turns"], evidence["cards"][c["id"]], rows) for c, rows in items
    ]
    hits, spans = screen(r, raw, words, evidence["mask"].get(code, []))
    editorial = [
        v["interpretation"]["editorial_overlay"]
        for v in changes
        if v["applied"] == "layer"
    ]
    for change in changes:
        change["delta"] = [
            {"n": n, "before": r["turns"][n], "after": copy.deepcopy(data["turns"][n])}
            for n in change["targets"]
            if r["turns"][n] != data["turns"][n]
        ]
        if change["applied"] == "redaction":
            change["masks"] = spans
            require(
                all(
                    any(
                        a <= r["turns"][n]["start"] and r["turns"][n]["end"] <= b
                        for a, b in spans
                    )
                    for n in change["targets"]
                ),
                "incomplete redaction",
            )
    safe = []
    drops = []
    for t in data["turns"]:
        touched = any(intersects(t, *p) for p in spans)
        if touched:
            drops.append(t["n"])
            if t["speaker"] != "U" and "pii" not in t["flags"]:
                t["flags"].append("pii")
        visible = {k: t[k] for k in ("n", "start", "end", "part", "role")}
        visible["text"] = "[скрыто]" if touched else t["text"]
        safe.append(visible)
    for p in data["qc"]:
        p["turns"] = [
            dict(
                **{k: t[k] for k in ("start", "end", "role", "text")},
                flags=sorted(set(t["flags"]) & server.qc.FLAGS),
            )
            for t in data["turns"]
            if t["part"] == p["number"]
        ]
    server.validate(data["qc"], source)
    windows = screen_windows(r, spans, editorial, evidence)
    participant = [
        t["n"]
        for t in data["turns"]
        if t["speaker"] != "U"
        and t["role"] in ("client", "seller")
        and not any(intersects(t, *p) for p in editorial)
    ]
    return dict(
        data,
        version="owner-derived-1",
        parent=evidence["lock"],
        status="pending",
        confirmations=[],
        released=False,
        masks=spans,
        masked_turns=drops,
        findings=hits,
        windows=windows,
        changes=changes,
        analysis={
            "participant_turns_provisional": participant,
            "exclude_intervals": editorial,
            "natural_dynamics": not r["excluded"],
            "separate_parts": True,
        },
    ), safe
