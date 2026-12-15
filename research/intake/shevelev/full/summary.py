"""Recompute source-stratified public aggregates from the sealed private export."""

import csv
import io
import json
import sys
from collections import Counter

from align_full import SEED
from assemble import merge_time
from capture import W, digest, enc, read, require, save, sha
from timing import gaps


def counts(r):
    code = r["code"]
    a, b = [read(W / m / (code + ".json")) for m in "AB"]
    ws = r["windows"]
    conflicted = [w for w in ws if w["conflict"]]
    unresolved = [w for w in ws if w["decision"]["question"]]
    controls = [w for w in ws if w["sample"]]
    (ref,) = [w for w in ws if w.get("reference")]
    raw = read(W / "compare" / (code + ".json"))
    require(
        raw["seed"] == SEED
        and all(
            all(v[k] == value for k, value in w.items())
            for v, w in zip(ws, raw["windows"], strict=True)
        ),
        "Changed sample",
    )
    require(
        sorted(n for q in r["questions"] for n in q["refs"])
        == [w["n"] for w in unresolved],
        "Question links",
    )
    groups = {i for i in range(1, len(r["bounds"]) + 1)}

    def duration(wins):
        return sum(
            merge_time(w["listen"] for w in wins if w["part"] == p) for p in groups
        )

    require(duration(ws) == r["bounds"][-1][-1], "Missing coverage")
    require(not list(gaps(r, r["turns"])), "Inspect quiet intervals " + code)
    return {
        "records": 1,
        "parts": len(groups),
        "seconds": r["frames"][-1][-1] / r["hz"],
        "excluded": int(r["excluded"]),
        "a_clips": len(a["clips"] or []),
        "b_clips": len(b["clips"]),
        "a_rows": len(a["turns"]),
        "b_rows": len(b["turns"]),
        "old_windows": len(r["H"]),
        "windows": len(ws),
        "channels_replay": len(ws) * len(r["sha"]),
        "conflicts": len(conflicted),
        "closed": sum(not w["decision"]["question"] for w in conflicted),
        "pending_conflicts": sum(w["decision"]["question"] for w in conflicted),
        "other_pending": sum(not w["conflict"] for w in unresolved),
        "pending": len(unresolved),
        "cards": len(r["questions"]),
        "sample": len(controls),
        "sample_pending": sum(w["decision"]["question"] for w in controls),
        "eligible": len(ws) - len(conflicted),
        "none_eligible": int(len(ws) == len(conflicted)),
        "question_ms": duration(unresolved),
        "sample_ms": duration(controls),
        "union_ms": duration(controls + unresolved),
        "ref_ms": ref["end"] - ref["start"],
        "rows": len(r["turns"]),
        "speech_or_words": sum(bool(t["norm"]) for t in r["turns"]),
        "timing": len(r["support"]),
        "old_empty": sum(not t["norm"] for t in r["H"]),
        "masked": sum("masked" in t["flags"] for t in r["turns"]),
        "unclear": sum("unclear" in t["flags"] for t in r["turns"]),
        "overlap": sum("overlap" in t["flags"] for t in r["turns"]),
        "changed": len(read(W / "final" / (code + ".json"))["changes"]),
        "priority": sum(w.get("pilot") == "priority" for w in ws),
        "priority_pending": sum(w.get("pilot") == "priority" for w in unresolved),
    }


def audit_journal(records):
    log = [json.loads(line) for line in (W / "journal.jsonl").read_bytes().splitlines()]
    for r in records:
        by = [e for e in log if e["id"] == r["id"]]
        order = [e["action"] for e in by]
        require(
            max(order.index(k) for k in ("A", "B"))
            < order.index("compare")
            < order.index("propose"),
            "Unexpected sequence",
        )
        for action in ("A", "B", "input", "compare", "propose"):
            last = [entry for entry in by if entry["action"] == action][-1]
            require(
                sha(W / last["path"]) == last["sha256"]
                and last["source"] == r["sha"]
                and last["intervals"] == r["bounds"],
                "Ledger",
            )
    return Counter(e["action"] for e in log)


def report():
    base = W / "delivery"
    release = read(base / "release.json")
    doc = read(base / release["lock"][:12] / "Full/machine.json")
    lock = doc.pop("lock")
    rs = doc["records"]
    require(
        lock == digest(enc(doc)) == release["lock"]
        and not doc["missing"]
        and len(rs) == 53,
        "Not full or modified",
    )
    entries = audit_journal(rs)
    table = {r["code"]: counts(r) for r in rs}
    rows = []
    for group in ["P0", *(f"B{i}" for i in range(1, 7)), "new", "SH", "C0", "IB"]:
        subset = [
            r
            for r in rs
            if group == r["batch"]
            or (group == "new" and r["batch"].startswith("B"))
            or (group == "SH" and r["kind"] == "calls")
        ]
        row = {"batch": group, "groups": len({r["group"] for r in subset})}
        for key in next(iter(table.values())):
            row[key] = round(sum(table[r["code"]][key] for r in subset), 7)
        rows.append(row)
    buf = io.StringIO()
    out = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    save(
        W / "summary.json",
        {"lock": lock, "ledger": dict(entries), "by_code": table, "by_batch": rows},
        False,
    )
    sys.stdout.write(buf.getvalue())


if __name__ == "__main__":
    report()
