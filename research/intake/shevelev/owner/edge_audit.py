"""Read the issued owner-derived-1 release without regenerating or modifying it."""

import base64
import csv
import io
import json
import math
import os
import wave
import zipfile
from collections import Counter

import numpy as np
from build_owner import emit
from deliver import DEST, verified
from owner_inputs import (
    HOME,
    LOCK,
    OUT,
    catalog,
    digest,
    enc,
    require,
    sha,
    unbox,
    verify_source,
)
from owner_review import merge

AREA = HOME.parent / "S2-edges"
TARGET = AREA / "delivery"
AUDIT = AREA / "audit"
HTML = "5724b102e38638f384f4d38fca934241415abd5b12b3d74647a3966de83f4aaf"
OWNER = "da15a5075fc68f9282b535a085b0d823c0f5af4b2165f3414ffd99dd7ee9016f"
AUDIO = "6abdb71e855410a200d8e2d6599dbae42a0445a0fd7583b034fd40ef5728560f"
PAIRS = {"T00": "Q07", "T01": "Q08", "T07": "Q09"}
RATE = 16  # samples per ms


def extract(html):
    require(digest(html) == HTML, "Report.html SHA")
    doc = json.JSONDecoder().raw_decode(html.decode().split("const data = ", 1)[1])[0]
    items = [x for x in doc["queue"] if x["kind"] == "priority"]
    require(
        len(items) == 3 and {x["code"]: x["title"] for x in items} == PAIRS,
        "priority IDs",
    )
    return doc["records"], {x["code"]: x for x in items}


def decode(bs):
    with wave.open(io.BytesIO(bs)) as w:
        require(
            w.getparams()[:3] == (1, 2, 16000) and w.getcomptype() == "NONE", "format"
        )
        y = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        require(len(y) == w.getnframes() and len(y) % RATE == 0, "length")
        return y


def part(y, a, b):
    return y[RATE * a : RATE * b]


def measure(y):
    rms = float(np.sqrt(np.mean(y.astype(np.float64) ** 2))) if len(y) else None
    return {
        "ms": len(y) // RATE,
        "nonzero": int(np.count_nonzero(y)),
        "rms_pcm16": round(rms, 4) if rms is not None else None,
        "rms_dbfs": round(20 * math.log10(rms / 32768), 4) if rms else None,
    }


def subtract(a, b, masks):
    """Emit disjoint unmasked [start,end) intervals. Never stitch across a hole."""
    for left, right in masks:
        if left >= b:
            break
        if a < left:
            yield [a, left]
        a = max(a, right)
    if a < b:
        yield [a, b]


def time_windows(r):
    if r["excluded"]:
        return []
    blocked = merge(r["masks"] + r["analysis"]["exclude_intervals"])
    return [
        {"part": i, "span": span}
        for i, (a, b) in enumerate(r["bounds"], 1)
        for span in subtract(a, b, blocked)
    ]


def same_window(windows, start, end):
    """The entire event including both flanking boundaries must be observable."""
    return any(a <= start < end <= b for a, b in (w["span"] for w in windows))


def check_pcm(y, src, masks):
    require(len(y) == len(src) and len(y) % RATE == 0, "PCM length")
    require(masks == merge(masks), "mask order or overlap")
    hidden = np.zeros(len(y), dtype=bool)
    for a, b in masks:
        require(
            type(a) is type(b) is int and 0 <= a < b <= len(y) // RATE, "mask bounds"
        )
        hidden[a * RATE : b * RATE] = True
    require(not np.any(y[hidden]), "nonzero mask")
    require(np.array_equal(y[~hidden], src[~hidden]), "outside differs")
    return {
        "samples": len(y),
        "hidden": int(hidden.sum()),
        "outside": int((~hidden).sum()),
        "nonzero_inside": 0,
        "outside_diff": 0,
    }


def preview(item, r, focus, y):
    lo, a, b, hi = [item[k] for k in ("left", "a", "b", "right")]
    require(
        [a, b] in r["masks"] and 0 <= lo <= a < b <= hi <= len(y) // RATE,
        "player bounds",
    )
    require(
        item["masks"] == [p for p in r["masks"] if p[0] < hi and p[1] > lo],
        "player masks",
    )
    raw = base64.b64decode(item["preview"], validate=True)
    clip = decode(raw)
    require(np.array_equal(clip, part(y, lo, hi)), "embedded PCM mismatch")
    nz = int(np.count_nonzero(part(clip, a - lo, b - lo)))
    require(nz == 0, "bad preview mask")

    def side(start, end):
        spans = list(subtract(start, end, r["masks"]))
        samples = [part(clip, i - lo, j - lo) for i, j in spans]
        return dict(
            spans=spans,
            **measure(
                np.concatenate(samples) if samples else np.array([], dtype="<i2")
            ),
        )

    hits = [
        h
        for h in r["findings"]
        if not h["located_elsewhere"] and h["span"][0] < b and a < h["span"][1]
    ]
    require(merge(h["span"] for h in hits) == [[a, b]], "union mismatch")
    return {
        "code": r["code"],
        "card": item["title"],
        "focus": focus,
        "mask": [a, b],
        "mask_ms": b - a,
        "player": [lo, hi],
        "duration_ms": hi - lo,
        "clip_sha256": digest(raw),
        "all_zero": not bool(clip.any()),
        "mask_nonzero": nz,
        "preview_diff": 0,
        "left": side(lo, a),
        "right": side(b, hi),
        "causes": dict(Counter(h["reason"] for h in hits)),
        "union_inputs": hits,
    }


def active_ms(y):
    """20 ms frames above -48 dBFS; energy is not a speech classifier."""
    n = len(y) // 320
    windows = y[: 320 * n].astype(float).reshape(-1, 320)
    return (
        int(
            np.count_nonzero(
                np.mean(windows**2, axis=1) > (32768 * 10 ** (-48 / 20)) ** 2
            )
        )
        * 20
    )


def side_info(r, y, idx, before):
    """Stay on the same side of both the edit and the neighbouring mask."""
    masks = r["masks"]
    a, b = masks[idx]
    t = a if before else b - 1
    i, (start, end) = next(
        (i, p) for i, p in enumerate(r["bounds"], 1) if p[0] <= t < p[1]
    )
    if before:
        lo = max(start, masks[idx - 1][1] if idx else start)
        hi = a
        stop = "previous_mask" if lo > start else "edit" if start else "file_start"
    else:
        lo = b
        hi = min(end, masks[idx + 1][0] if idx + 1 < len(masks) else end)
        stop = (
            "next_mask"
            if hi < end
            else "edit"
            if end < r["bounds"][-1][1]
            else "file_end"
        )
    turns = [
        t
        for t in r["turns"]
        if t["part"] == i
        and t["speaker"] != "U"
        and t["norm"]
        and t["start"] < hi
        and t["end"] > lo
        and t.get("layer") != "editorial_comment"
    ]
    # Prefer ~8 s, align the outer cut with a phrase and include the nearest
    # marked utterance even if the old preview only contained silence.
    x, z = lo, hi
    if hi - lo > 8000:
        if before:
            starts = [t["start"] for t in turns if t["start"] <= hi - 8000]
            x = max(lo, max(starts) - 100) if starts else hi - 8000
        else:
            ends = [t["end"] for t in turns if t["end"] >= lo + 8000]
            z = min(hi, min(ends) + 100) if ends else lo + 8000
    segment = part(y, x, z)
    active = active_ms(segment)
    no_signal = not bool(segment.any())
    complete = any(t["start"] >= x and t["end"] <= z for t in turns)
    if not len(segment):
        state = "no_interval"
    elif no_signal:
        state = "all_zero"
    elif not turns:
        state = "no_voice_anchor"
    elif active < 120:
        state = "low_signal"
    elif z - x < 1000:
        state = "short"
    elif not complete:
        state = "partial_turn"
    else:
        state = "context"
    return {
        "part": i,
        "available": [lo, hi],
        "stop": stop,
        "span": [x, z],
        "active_ms": active,
        "state": state,
        "complete_turn": complete,
        "weak": state != "context",
        **measure(segment),
    }


def scan(r, y):
    require(len(y) == r["bounds"][-1][1] * RATE, "record duration")
    pairs = []
    for idx, span in enumerate(r["masks"]):
        pairs.append(
            {
                "mask": span,
                "before": side_info(r, y, idx, True),
                "after": side_info(r, y, idx, False),
            }
        )
    sides = [p[s] for p in pairs for s in ("before", "after")]
    ms = sum(b - a for a, b in r["masks"])
    n = len(sides)
    weak = sum(t["weak"] for t in sides)
    row = {
        "code": r["code"],
        "duration_ms": len(y) // RATE,
        "mask_count": len(pairs),
        "muted_ms": ms,
        "muted_pct": round(ms * 100 * RATE / len(y), 4),
        "longest_ms": max((b - a for a, b in r["masks"]), default=0),
        "sides": n,
        "no_interval": sum(t["state"] == "no_interval" for t in sides),
        "no_signal": sum(t["state"] == "all_zero" for t in sides),
        "weak_sides": weak,
        "weak_pct": round(100 * weak / n, 4) if n else None,
    }
    return row, pairs


def rank(data):
    for col, name in [
        ("muted_pct", "share_rank"),
        ("longest_ms", "length_rank"),
        ("weak_pct", "context_rank"),
    ]:
        values = [x[col] for x in data if x[col] is not None]
        for x in data:
            x[name] = (
                1 + sum(v > x[col] for v in values) if x[col] is not None else None
            )
    return sorted(
        data,
        key=lambda x: (-x["muted_pct"], -x["longest_ms"], -x["weak_sides"], x["code"]),
    )


def export(rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def run():
    os.umask(0o077)
    require(
        sha(DEST / "Owner-Review.zip") == OWNER
        and sha(DEST / "Owner-Audio.zip") == AUDIO,
        "archive SHA",
    )
    html = (DEST / "Report.html").read_bytes()
    idx, items = extract(html)
    f, mp, quick, _ = unbox()
    meta, rows, edits = catalog()
    calls = {t["code"]: t for t in f["records"] if t["kind"] == "calls"}
    require(len(calls) == len(idx) == 47 and set(calls) == set(idx), "inventory")
    require(
        sha(OUT / "summary/records.json")
        == "f822cd33e1a3e7feb8c8adc7f689438947e41743a93af88e3e9a7f4a135107c0",
        "registry",
    )
    metrics = []
    risks = []
    windows = {}
    sides = {}
    checks = {}
    with (
        zipfile.ZipFile(DEST / "Owner-Review.zip") as kit,
        zipfile.ZipFile(DEST / "Owner-Audio.zip") as audio,
    ):
        require(
            kit.namelist().count("Owner/Report.html") == 1
            and kit.read("Owner/Report.html") == html,
            "ZIP copy",
        )
        require(len(audio.namelist()) == 47, "audio inventory")
        for r in verified():
            code = r["code"]
            old = calls[code]
            require(kit.read("Owner/records/" + code + ".json") == enc(r), "record")
            require(
                r["bounds"] == old["bounds"]
                and r["sha"] == old["sha"]
                and idx[code]["id"] == r["id"] == old["id"],
                "linkage",
            )
            raw = audio.read(f"Owner/audio/{code}.wav")
            require(
                raw == (OUT / code / "candidate.wav").read_bytes()
                and digest(raw) == r["wav_sha256"] == idx[code]["wav"],
                "candidate SHA",
            )
            src, _ = verify_source(old, meta[code], rows, edits)
            require(digest(src) == r["input_pcm_sha256"], "normalised source")
            y = decode(raw)
            checks[code] = dict(
                wav_sha256=digest(raw),
                input_sha256=digest(src),
                **check_pcm(y, np.frombuffer(src, dtype="<i2"), r["masks"]),
            )
            require(
                r["masks"]
                == merge(
                    h["span"] for h in r["findings"] if not h["located_elsewhere"]
                ),
                "evidence",
            )
            if code in items:
                title = PAIRS[code]
                card = next(x for x in quick["records"] if x["id"] == title)
                focus = next(x for x in mp["quick9"] if x["card_id"] == title)
                change = next(x for x in r["changes"] if x["id"] == title)
                require(
                    focus["focus_ms"] == card["focusInSourceMs"]
                    and card["code"] == focus["code"] == code
                    and change["keys"] == card["keys"]
                    and change["masks"] == r["masks"],
                    "Quick9",
                )
                metrics.append(preview(items[code], r, focus["focus_ms"], y))
            row, sides[code] = scan(r, y)
            risks.append(row)
            windows[code] = {
                "wav_sha256": r["wav_sha256"],
                "excluded_speed": r["excluded"],
                "masks": r["masks"],
                "editorial": r["analysis"]["exclude_intervals"],
                "windows": time_windows(r),
            }
            emit(
                AUDIT / (code + ".json"),
                enc({"verification": checks[code], "edges": sides[code]}),
            )
            print(code, "verified", flush=True)
    require(
        len(checks) == 47 and len(metrics) == 3 and len(set(checks)) == 47, "completion"
    )
    ranked = rank(risks)
    summary = {
        "release": LOCK,
        "html": HTML,
        "archive": OWNER,
        "audio": AUDIO,
        "verified": len(checks),
        "pcm_totals": {
            key: sum(c[key] for c in checks.values())
            for key in (
                "samples",
                "hidden",
                "outside",
                "nonzero_inside",
                "outside_diff",
            )
        },
        "edge_states": dict(
            Counter(
                p[d]["state"]
                for s in sides.values()
                for p in s
                for d in ("before", "after")
            )
        ),
        "preview_count": len(metrics),
        "masks": sum(d["mask_count"] for d in ranked),
        "usable_timing_ms": sum(
            b - a
            for item in windows.values()
            for w in item["windows"]
            for a, b in [w["span"]]
        ),
    }
    emit(TARGET / "Mask-risks.csv", export(ranked))
    emit(AUDIT / "risk.json", enc(ranked))
    emit(AUDIT / "priority.json", enc(metrics))
    emit(AUDIT / "timing.json", enc(windows))
    emit(AUDIT / "summary.json", enc(summary))
    print(enc(summary).decode())


if __name__ == "__main__":
    run()
