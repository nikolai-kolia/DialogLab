"""Audit proposed speech against original channel activity. No automatic word rewriting."""

import base64
import json
import sys

import numpy as np
from align_full import norm, validate
from capture import W, digest, get, log, read, require, save, sha, tableget


def load_final(code):
    path = W / "final" / (code + ".json")
    r = tableget(code)
    h = sha(path)
    require(h == read(path.with_suffix(".lock"))["sha"], "Proposal drift")
    return r, read(path)["turns"], h


def signal(r, ch):
    path = W / "input" / r["code"] / f"{ch}.wav"
    require(sha(path) == r["listen"][ch], "PCM drift")
    return np.frombuffer(path.read_bytes(), dtype="<i2", offset=44).astype(float)


def channel(r, t):
    return 0 if len(r["sha"]) == 1 else t.get("channel", int(t["speaker"] != "A"))


def gaps(r, ts):
    audio = [signal(r, i) for i in range(len(r["sha"]))]
    for t in ts:
        if not t["norm"]:
            continue
        idx = channel(r, t)
        data = audio[idx]
        a, b = t["start"], t["end"]
        if np.max(np.abs(data[a * 16 : b * 16]), initial=0) < 40:
            yield t["n"]


def context(r, t):
    lo, hi = r["bounds"][t["part"] - 1]
    return [max(t["start"] - 3000, lo), min(t["end"] + 3000, hi)]


def support(r, t):
    a, b = context(r, t)
    x = signal(r, channel(r, t))[16 * a : 16 * b]
    active = np.abs(x[: len(x) // 320 * 320].reshape(-1, 320)).max(1) >= 40
    segments = []
    for l, u in (
        np.flatnonzero(np.diff(np.r_[False, active, False])).reshape(-1, 2).tolist()
    ):
        if segments and a + l * 20 - segments[-1][1] < 220:
            segments[-1][1] = a + u * 20
        else:
            segments.append([a + l * 20, a + u * 20])
    return segments


def clip(r, t):
    return get(r, channel(r, t), *context(r, t))


def record(code, updates):
    r, ts, h = load_final(code)
    for k, item in updates.items():
        t = ts[int(k)]
        times, _text, reason, *extra = item
        require(len(reason) > 8, "Provide ground")
        if times:
            require(
                len(times) == 2
                and max(abs(times[0] - t["start"]), abs(times[1] - t["end"])) <= 5000,
                "Shift >5s",
            )
        if extra:
            require(
                set(extra[0]) <= {"flags", "role", "speaker", "channel"},
                "Unexpected field",
            )
    dst = W / "timing" / (code + ".json")
    save(
        dst,
        {
            "version": "support-1",
            "code": code,
            "sha": h,
            "updates": updates,
            "audio": {k: digest(clip(r, ts[int(k)])) for k in updates},
        },
    )
    apply(r, ts)
    log(
        r,
        "support",
        dst,
        intervals=[context(r, ts[int(k)]) for k in updates],
        next="owner",
    )
    print(code, len(updates), sha(dst))


def apply(r, ts):
    code = r["code"]
    path = W / "timing" / (code + ".json")
    if not path.exists():
        return ts, []
    d = read(path)
    require(
        d["sha"] == sha(W / "final" / (code + ".json"))
        and d["code"] == code
        and d["version"] == "support-1",
        "Timing origin",
    )
    out = [dict(t, replay_n=t["n"]) for t in ts]
    ledger = []
    for k, (times, text, reason, *extra) in d["updates"].items():
        t = out[int(k)]
        require(d["audio"][k] == digest(clip(r, t)), "Timing source")
        ledger.append({"before": t.copy(), "reason": reason, "audio": d["audio"][k]})
        if times:
            t["start"], t["end"] = times
        if text is not None:
            t.update(text=text, norm=norm(text))
        if extra:
            t.update(extra[0])
        t["support_edit"] = len(ledger) - 1
    out.sort(key=lambda t: (t["part"], t["start"]))
    for i, t in enumerate(out):
        t["n"] = i
    validate(r, out)
    return out, ledger


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "scan":
        for path in sorted((W / "final").glob("*.lock")):
            r, ts, _ = load_final(path.stem)
            ts, ed = apply(r, ts)
            bad = list(gaps(r, ts))
            dup = [
                (t["n"], s["n"])
                for t in ts
                for s in ts[t["n"] + 1 : t["n"] + 4]
                if t["norm"] == s["norm"]
                and len(s["norm"]) >= 3
                and t["end"] + 600 > s["start"]
            ]
            if bad or dup:
                print(path.stem, bad, dup)
    elif cmd == "read":
        code, *nums = args
        r, ts, _ = load_final(code)
        for k in nums:
            t = ts[int(k)]
            idx = channel(r, t)
            print(
                json.dumps(
                    [
                        k,
                        idx,
                        context(r, t),
                        support(r, t),
                        [
                            (s["n"], s["start"], s["end"], s["text"])
                            for s in ts[max(t["n"] - 5, 0) : t["n"] + 6]
                            if channel(r, s) == idx and s["norm"]
                        ],
                    ],
                    ensure_ascii=False,
                ),
                base64.b64encode(clip(r, t)).decode(),
                sep="\t",
            )
    elif cmd == "save":
        record(args[0], json.load(sys.stdin))
