"""Preserve rather than replace any provisional explanation superseded on replay."""

import sys

from capture import W, log, read, require, save, sha
from replay import packet, verify


def record(code, idx, reason):
    d, r = packet(code)
    verify(code, [idx])
    require(len(reason) > 10, "Missing reason")
    file = W / "notes" / f"{code}-{idx}.json"
    save(
        file,
        {
            "code": code,
            "n": idx,
            "source": r["sha"],
            "input": sha(W / "final" / f"{code}.json"),
            "reason": reason,
        },
    )
    log(r, "clarify", file, intervals=[d["windows"][idx]["listen"]], next="owner")


def explain(r, action):
    code = r["code"]
    file = W / "notes" / f"{code}-{action['n']}.json"
    if not file.exists():
        return action
    note = read(file)
    require(
        note["code"] == code
        and note["n"] == action["n"]
        and note["source"] == r["sha"]
        and note["input"] == sha(W / "final" / f"{code}.json"),
        "Correction origin",
    )
    return dict(action, previous_reason=action["reason"], reason=note["reason"])


if __name__ == "__main__":
    record(sys.argv[1], int(sys.argv[2]), sys.stdin.read().strip())
