"""Fix channel-to-voice exceptions heard on the original separate tracks."""

import json
import sys

from align_full import validate
from capture import W, log, read, require, save, sha
from timing import channel, load_final


def paint(r, ts):
    code = r["code"]
    out = [t.copy() for t in ts]
    for t in out:
        t["channel"] = channel(r, t)
    path = W / "voices" / (code + ".json")
    if not path.exists():
        return out, []
    v = read(path)
    require(
        v["input"] == sha(W / "final" / (code + ".json"))
        and v["source"] == r["sha"]
        and v["code"] == code,
        "Voice origin",
    )
    rows = read(W / "final" / (code + ".json"))["turns"]
    mapping = {}
    for i, entry in enumerate(v["decisions"]):
        for ref in entry["ids"]:
            key = rows[ref]["n"]
            require(key not in mapping, "Repeated link")
            mapping[key] = (i, entry["speaker"])
    for t in out:
        key = t.get("replay_n", t["n"])
        if key in mapping:
            t["voice_edit"], t["speaker"] = mapping.pop(key)
    require(not mapping, "Missing turn")
    validate(r, out)
    return out, v["decisions"]


def record(code, entries):
    r, ts, h = load_final(code)
    require(len(r["sha"]) == 2, "Paired sources only")
    dst = W / "voices" / (code + ".json")
    for e in entries:
        require(e["ids"] and len(e["reason"]) > 8, "Empty note")
        for n in e["ids"]:
            require(ts[n]["n"] == n, "Wrong row")
        e["links"] = [
            {k: ts[j][k] for k in ("n", "origin", "ref", "start", "end", "speaker")}
            for j in e["ids"]
        ]
    save(dst, {"input": h, "source": r["sha"], "code": code, "decisions": entries})
    paint(r, ts)
    log(r, "voice", dst, intervals=r["bounds"], next="owner")
    print(code, sha(dst))


if __name__ == "__main__":
    record(sys.argv[1], json.load(sys.stdin))
