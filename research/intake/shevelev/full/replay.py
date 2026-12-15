"""Third listening, separate from the blind passes. Immutable decisions at window level."""

import base64
import json
import sys

from align_full import load, norm, target, validate
from capture import VER, W, digest, get, log, read, require, save, sha


def packet(code):
    d = load(code)
    r = d["record"]
    require(d["locks"] == [sha(target(m, code)) for m in "AB"], "Lock changed")
    return d, r


def manifest(code):
    d, r = packet(code)
    return [
        [w["n"], *w["listen"], ch]
        for w in d["windows"]
        for ch in range(len(r["listen"]))
    ]


def audio(code, n, ch):
    d, r = packet(code)
    return get(r, ch, *d["windows"][n]["listen"])


def show(code, first, last):
    d, _r = packet(code)
    out = []
    for w in d["windows"][first : last + 1]:
        out.append(
            f"{w['n']}. {w['start'] / 1000:g}-{w['end'] / 1000:g} "
            + ",".join(w["risks"])
        )
        for key in "AB":
            rows = [d[key][j] for j in w[key]]
            out.append(
                key
                + " "
                + " ".join(
                    f"{t['n']}{t['speaker']}{t['role'][0]}@{t['start'] / 1000:g} "
                    + t["text"]
                    for t in rows
                )
            )
    return "\n".join(out)


def receipt(code, n, ch):
    d, r = packet(code)
    save(
        W / "heard" / code / f"{n}_{ch}.json",
        {
            "source": r["sha"][ch],
            "range": d["windows"][n]["listen"],
            "sha": digest(audio(code, n, ch)),
        },
    )


def verify(code, ns):
    d, r = packet(code)
    for n in ns:
        for ch in range(len(r["listen"])):
            o = read(W / "heard" / code / f"{n}_{ch}.json")
            require(
                o
                == {
                    "source": r["sha"][ch],
                    "range": d["windows"][n]["listen"],
                    "sha": digest(audio(code, n, ch)),
                },
                "No matched replay",
            )


def patch(d, changes):
    rows = [dict(t, origin="A", ref=t["n"]) for t in d["A"]]
    extras = []
    for k, item in changes.items():
        key = int(k.lstrip("+"))
        if k.startswith("+"):
            t = d["B"][key].copy()
            t["speaker"] = d["maps"][t["part"] - 1]["mapping"].get(
                t["speaker"], t["speaker"]
            )
            t.update(origin="B", ref=key)
            extras.append(t)
        else:
            t = rows[key]
        if item is None:
            t["remove"] = True
            continue
        if isinstance(item, str):
            item = {"text": item} if item else {}
        require(
            set(item) <= {"text", "speaker", "role", "flags", "start", "end"},
            "Unknown edit",
        )
        require(
            all(abs(t[k] - item.get(k, t[k])) <= 5000 for k in ("start", "end")),
            f"Time change >5s {k}",
        )
        t.update(item)
        t["norm"] = norm(t["text"])
        if item:
            t["origin"] = "replay"
    result = sorted(
        (t for t in rows + extras if not t.get("remove")),
        key=lambda t: (t["part"], t["start"]),
    )
    for j, t in enumerate(result):
        t["n"] = j
    validate(d["record"], result)
    return result


def commit(code, notes, changes):
    d, r = packet(code)
    windows = d["windows"]
    if isinstance(notes, str):
        notes = notes.strip().splitlines()
    require(len(notes) == len(windows), f"Need {len(windows)} notes, have {len(notes)}")
    actions = []
    for n, (note, w) in enumerate(zip(notes, windows, strict=True)):
        note = note.strip()
        require(
            len(note) > 9 and note[0] in "!?=.",
            "Each note starts ! unresolved or = resolved",
        )
        actions.append(
            {
                "n": n,
                "question": note[0] in "!?",
                "reason": note[1:].strip(),
                "refs": w["key"],
            }
        )
    verify(code, range(len(windows)))
    result = patch(d, changes)
    p = W / "final" / (code + ".json")
    save(
        p,
        {
            "version": VER,
            "code": code,
            "id": r["id"],
            "source": r["sha"],
            "method": "audio_replay_with_context",
            "compare": sha(W / "compare" / (code + ".json")),
            "actions": actions,
            "changes": changes,
            "turns": result,
        },
    )
    save(p.with_suffix(".lock"), {"sha": sha(p)})
    log(r, "propose", p, intervals=r["bounds"], next="owner")
    print(code, len(actions), "open", sum(a["question"] for a in actions), sha(p))


if __name__ == "__main__":
    cmd, code, *extra = sys.argv[1:]
    if cmd == "show":
        print(show(code, *map(int, extra)))
    elif cmd == "plan":
        print(json.dumps(manifest(code)))
    elif cmd == "read":
        sys.stdout.write(base64.b64encode(audio(code, *map(int, extra))).decode())
    elif cmd == "heard":
        receipt(code, *map(int, extra))
    elif cmd == "save":
        try:
            commit(code, **json.load(sys.stdin))
        except Exception as e:
            log(
                load(code)["record"],
                "error",
                step="replay",
                error=type(e).__name__,
                next="retry",
            )
            raise
