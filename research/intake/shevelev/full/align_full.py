"""Align locked passes in source time. Freeze controls before replaying audio."""

import itertools
import random
import re
import sys
from difflib import SequenceMatcher

from capture import (
    HERE,
    LOCK,
    PILOT,
    ROOT,
    VER,
    W,
    digest,
    get,
    log,
    read,
    require,
    save,
    sha,
    tableget,
    target,
)

sys.path.insert(0, str(HERE.parent / "editor"))
import server

SEED = 20261215


def materialize(code, mode):
    r = tableget(code)
    p = target(mode, code)
    if mode == "A" and "pilot" in r:
        f = PILOT / "blind" / (r["id"] + ".json")
        require(
            sha(PILOT / "blind.sha256.json") == LOCK
            and sha(f) == r["pilot"] == read(PILOT / "blind.sha256.json")[f.name],
            "Pilot mismatch",
        )
        d = read(f)
        require(
            d["call_id"] == r["id"]
            and d["source_sha256"] == r["sha"][0]
            and d["version"] == "astra-blind-1",
            "Pilot identity",
        )
        turns = []
        for i, (part, (a, b)) in enumerate(
            zip(d["parts"], r["bounds"], strict=True), 1
        ):
            require(
                [part["start"], part["end"]] == [a, b] and part["number"] == i, "splice"
            )
            for t in part["turns"]:
                t["part"] = i
                if t.pop("noise"):
                    t["flags"].append("noise")
                turns.append(t)
        if not p.exists():
            save(
                p,
                {
                    "code": code,
                    "id": r["id"],
                    "group": r["group"],
                    "source": r["sha"],
                    "version": VER,
                    "mode": mode,
                    "method": "astra-blind-1",
                    "pilot_sha256": sha(f),
                    "model_build": None,
                    "timing": "approximate_ms",
                    "clips": None,
                    "turns": turns,
                },
            )
            save(p.with_suffix(".lock"), {"sha": sha(p)})
            log(r, mode, p, intervals=r["bounds"], next="B")
    require(sha(p) == read(p.with_suffix(".lock"))["sha"], "Modified pass")
    data = read(p)
    require(
        (
            data["id"],
            data["code"],
            data["source"],
            data["group"],
            data["mode"],
            data["version"],
        )
        == (r["id"], code, r["sha"], r["group"], mode, VER),
        "Pass origin",
    )
    if "pilot" in r and mode == "A":
        require(
            data["turns"] == turns and data["pilot_sha256"] == r["pilot"],
            "Pilot changes",
        )
    else:
        audit_clips(r, data["clips"])
    validate(r, data["turns"])
    return data["turns"]


def audit_clips(r, clips):
    seen = set()
    rights = {
        (i, c): a
        for i, (a, b) in enumerate(r["bounds"], 1)
        for c in range(len(r["listen"]))
    }
    for ev in clips:
        i, a, b, ch = ev["clip"]
        left, right = r["bounds"][i - 1]
        require(
            (i, a, b, ch) not in seen
            and left <= a < b <= right
            and (i, ch) in rights
            and a <= rights[i, ch] < b,
            "gap, order or duplicate",
        )
        require(digest(get(r, ch, a, b)) == ev["sha"], "Mismatch WAV")
        rights[i, ch] = b
        seen.add((i, a, b, ch))
    require(
        all(b == r["bounds"][i - 1][1] for (i, c), b in rights.items()), "Truncated"
    )


def validate(r, turns):
    seen = set()
    require(
        {t["part"] for t in turns} == set(range(1, 1 + len(r["bounds"]))),
        "Missing part",
    )
    for t in turns:
        a, b = r["bounds"][t["part"] - 1]
        key = t["part"], t["speaker"], t["start"], t["end"], t["text"]
        require(
            key not in seen
            and a <= t["start"] < t["end"] <= b
            and t["role"] in server.ROLES
            and re.fullmatch("[A-Z]", t["speaker"])
            and len(t["text"]) <= 10000,
            "Invalid turn",
        )
        seen.add(key)


def norm(text):
    return re.findall(
        "[а-яa-z0-9]+", re.sub(r"\[[^]]*\]", " ", text.lower().replace("ё", "е"))
    )


def overlap(t, u):
    return max(0, min(t["end"], u["end"]) - max(t["start"], u["start"]))


def audio_map(r, A, B, i):
    import numpy as np

    # A and B label the same signal. Compare spectra of their speaking spans and time support.
    sel = lambda ts: [
        t for t in ts if t["part"] == i and t["speaker"] != "U" and norm(t["text"])
    ]
    X, Y = map(sel, (A, B))
    l = sorted({t["speaker"] for t in X})
    m = sorted({t["speaker"] for t in Y})
    if len(r["paths"]) == 2:
        return {"mapping": {"A": "A", "B": "B"}, "method": "channel"}
    if not l or not m:
        return {"mapping": {}, "method": "unmapped"}
    a, b = r["bounds"][i - 1]
    audio = np.frombuffer(get(r, 0, a, b), dtype="<i2", offset=44).astype(float)
    frames = audio[: len(audio) // 320 * 320].reshape(-1, 320)
    spec = np.log1p(
        abs(np.fft.rfft(frames * np.hanning(320)))[:, 1:121].reshape(-1, 20, 6).mean(2)
    )
    spec -= spec.mean(axis=1, keepdims=True)

    def profile(ts, s):
        mask = np.zeros(len(frames), dtype=bool)
        for t in ts:
            if s == t["speaker"]:
                mask[(t["start"] - a) // 20 : (t["end"] - a) // 20] = True
        avg = np.mean(spec[mask], axis=0) if mask.any() else np.zeros(20)
        return avg / max(np.linalg.norm(avg), 1e-8), mask

    x = {s: profile(X, s) for s in l}
    y = {s: profile(Y, s) for s in m}
    score = {}
    for s, (f, k) in x.items():
        for v, (g, h) in y.items():
            joint = (k & h).sum() / max(1, (k | h).sum())
            score[s, v] = round(float(joint * (0.8 + 0.2 * max(0, f @ g))), 4)
    best = max(
        itertools.permutations(l + [None] * max(0, len(m) - len(l)), len(m)),
        key=lambda p: sum(score.get((s, v), 0) for s, v in zip(p, m, strict=True)),
    )
    return {
        "mapping": {
            v: s for s, v in zip(best, m, strict=True) if score.get((s, v), 0) > 0.04
        },
        "scores": {s + "-" + v: z for (s, v), z in score.items()},
        "method": "support-spectrum-20ms",
    }


def old(r):
    path = ROOT / r["old"]
    if not r["oldsha"]:
        return []
    require(sha(path) == r["oldsha"], "Changed old")
    d = read(path)
    rows = []
    if r["kind"] == "calibration":
        for t in d["windows"]:
            rows.append(
                {
                    "start": round(t["start_s"] * 1000),
                    "end": round(t["end_s"] * 1000),
                    "part": 1,
                    "channel": t["channel"],
                    "text": t["text"],
                }
            )
    else:
        require(
            d["source_sha256"] == r["sha"][0]
            and d["call_id"] == r["id"]
            and d["versions"]["clustering_modes"] == [-1, 2],
            "ASR source",
        )
        for p, (a, b) in zip(d["parts"], r["bounds"], strict=True):
            require((p["timing_policy"] == "excluded_speed") == r["excluded"], "speed")
            for t in p["asr_windows"]:
                rows.append(
                    {
                        "part": p["segment"],
                        "start": a + round(t["start_s"] * 1000),
                        "end": min(b, a + round(t["end_s"] * 1000)),
                        "text": t["text"],
                    }
                )
    return rows


def compare(code):
    r = tableget(code)
    # No reading of ASR until BOTH passes have passed the lock check.
    A, B = [materialize(code, m) for m in "AB"]
    H = old(r)
    for ts in (A, B, H):
        for j, t in enumerate(ts):
            t.update(n=j, norm=norm(t["text"]))
    pilot = {}
    if "pilot" in r:
        require(
            sha(PILOT / "comparison.json")
            == "9e5b241f76d0b916c2f27cf4a35cfa327599e5af19983e0dcd7880476d03d85f",
            "Old queue",
        )
        for c in read(PILOT / "comparison.json"):
            if c["qc"]["call_id"] == r["id"]:
                for q in c["queue"]:
                    pilot[q["start"]] = q
    windows = []
    maps = []
    for i, (a, b) in enumerate(r["bounds"], 1):
        m = audio_map(r, A, B, i)
        maps.append(m)
        for x in range(a, b, 10000 if len(r["paths"]) == 2 else 12000):
            y = min(x + (10000 if len(r["paths"]) == 2 else 12000), b)
            w = {
                "part": i,
                "start": x,
                "end": y,
                "n": len(windows),
                "key": code + "-" + str(len(windows)),
                "listen": [max(a, x - 2500), min(b, y + 2500)],
            }

            def select(rows, w=w, i=i):
                return [t for t in rows if t["part"] == i and overlap(w, t) > 0]

            s, t, h = map(select, (A, B, H))
            for key, ts in zip("ABH", (s, t, h), strict=True):
                w[key] = [v["n"] for v in ts]
            if x in pilot:
                q = pilot[x]
                require(q["end"] == y, "misaligned P0")
                w.update(
                    pilot_id=str(int(code[1:])) + "/" + str(q["number"]),
                    pilot=q["kind"],
                    previous=q["labels"],
                )
            windows.append(w)
    # Compare words across whole contiguous parts per matched voice, preserving original strings.
    reasons = [set() for _ in windows]
    for i, m in enumerate(maps, 1):

        def tokens(ts, i=i):
            return [(t, v) for t in ts if t["part"] == i for v in t["norm"]]

        for source in ("B", "H"):
            pairs = [(tokens(A), tokens(H))]
            if source == "B":
                ax = tokens(A)
                by = tokens(B)
                pairs = []
                for s in sorted(
                    {t["speaker"] for t, _ in ax}
                    | {m["mapping"].get(t["speaker"], "?") for t, _ in by}
                ):
                    pairs.append(
                        (
                            [(t, v) for t, v in ax if t["speaker"] == s],
                            [
                                (t, v)
                                for t, v in by
                                if m["mapping"].get(t["speaker"], "?") == s
                            ],
                        )
                    )
            for ax, by in pairs:
                sm = SequenceMatcher(
                    None, [v for t, v in ax], [v for t, v in by], autojunk=False
                )
                for op, l, u, v, z in sm.get_opcodes():
                    if op == "equal":
                        continue
                    for row, word in ax[l:u] + by[v:z]:
                        for w, rs in zip(windows, reasons, strict=True):
                            if (
                                w["part"] != i
                                or not w["start"] <= row["start"] < w["end"]
                            ):
                                continue
                            if source == "H":
                                rs.add("asr")
                                continue
                            if word in {
                                "э",
                                "ээ",
                                "а",
                                "м",
                                "мм",
                                "эм",
                                "ну",
                                "вот",
                                "угу",
                                "да",
                                "так",
                                "ага",
                                "ой",
                                "и",
                                "то",
                                "это",
                            }:
                                rs.add("short")
                                continue
                            rs.add("words")
                            if re.search(
                                r"^(?:\d|один|дв[ае]|три|четыр|пят|шест|сем|восем|девят|десят|сто$|тысяч|рубл|процент|минут|час|срок|сегодня|завтра|понедель|вторник|среду|четверг|пятниц|суббот|воскрес)",
                                word,
                            ):
                                rs.add("number")
                            if word in {
                                "не",
                                "ни",
                                "нет",
                                "нельзя",
                                "никогда",
                                "никак",
                                "без",
                            }:
                                rs.add("negative")
                            if re.search(
                                "пришл|отправ|позвон|встрет|запиш|договор|перезвон|подтвер|обеща|приед|закаж",
                                word,
                            ):
                                rs.add("commitment")
                            if op in ("delete", "insert") and max(u - l, z - v) >= 4:
                                rs.add("missing")
    for w, rs in zip(windows, reasons, strict=True):
        m = maps[w["part"] - 1]["mapping"]
        arows = [A[n] for n in w["A"]]
        brows = [B[n] for n in w["B"]]
        for t in arows + brows:
            rs.update(
                set(t["flags"])
                & {"noise", "pii", "masked", "unclear", "overlap", "edit", "music"}
            )
            if t["speaker"] not in "ABU":
                rs.add("extra")
            if re.search("тихо|тихая|шёпот|плохо слыш", t["text"].lower()):
                rs.add("quiet")
            if re.search(
                "телефон|адрес|почт[уы]|зовут|фамил|отчеств|номер|whatsapp|ватсап",
                t["text"].lower(),
            ):
                rs.add("pii")
        for t in brows:
            if not t["norm"]:
                continue
            if t["speaker"] not in m:
                rs.add("extra")
                continue
            for u in arows:
                if (
                    overlap(u, t) > 150
                    and u["speaker"] == m[t["speaker"]]
                    and u["role"] != t["role"]
                ):
                    rs.add("role")
        if not any(H[j]["norm"] for j in w["H"]):
            rs.add("empty_asr")
        if not any(t["norm"] for t in arows + brows) and any(
            H[j]["norm"] for j in w["H"]
        ):
            rs.add("gap")
        if w["start"] > 0 and w["start"] == r["bounds"][w["part"] - 1][0]:
            rs.add("splice")
        if w.get("pilot") == "priority":
            rs.add("priority")
        w["risks"] = sorted(rs)
        w["conflict"] = bool(
            rs.intersection(
                {
                    "words",
                    "negative",
                    "commitment",
                    "role",
                    "unclear",
                    "masked",
                    "priority",
                    "extra",
                    "gap",
                    "splice",
                    "missing",
                    "number",
                }
            )
        )
        w["sample"] = w.get("pilot") == "sample"
    eligible = [w for w in windows if not w["conflict"]]
    if not pilot and eligible:
        for w in random.Random(str(SEED) + ":" + r["id"]).sample(
            eligible, max(1, round(len(eligible) * 0.2))
        ):
            w["sample"] = True
    blind = random.Random(str(SEED) + ":reference:" + r["id"]).choice(windows)
    blind["reference"] = True
    result = {
        "record": r,
        "A": A,
        "B": B,
        "H": H,
        "maps": maps,
        "windows": windows,
        "seed": SEED,
        "version": VER,
        "locks": [sha(target(mode, code)) for mode in "AB"],
    }
    path = W / "compare" / (code + ".json")
    save(path, result)
    log(
        r,
        "compare",
        path,
        intervals=r["bounds"],
        control=[w["n"] for w in windows if w["sample"]],
        next="replay",
    )
    return result


def load(code):
    return read(W / "compare" / (code + ".json"))


def ready(code):
    return all(target(m, code).with_suffix(".lock").exists() for m in "AB")


if __name__ == "__main__":
    for code in sys.argv[1:] or read(W / "index.json"):
        if "pilot" in tableget(code):
            materialize(code, "A")
        if ready(code) and not (W / "compare" / (code + ".json")).exists():
            d = compare(code)
            print(code, len(d["windows"]), sum(x["conflict"] for x in d["windows"]))
