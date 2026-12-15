"""Recheck immutable inputs, list first gap and closed intervals. Never infer hearing from a player."""

import argparse

from align_full import compare, materialize
from assemble import check_one
from capture import ROOT, VER, W, read, require, save, sha, tableget, target


def audit(refresh=False):
    index = read(W / "index.json")
    result = []
    for code, r in index.items():
        state = {
            "code": code,
            "id": r["id"],
            "group": r["group"],
            "kind": r["kind"],
            "batch": r["batch"],
            "source": r["sha"],
            "seconds": r["frames"][-1][-1] / r["hz"],
            "completed": {},
            "missing": {},
            "errors": [],
        }
        try:
            require(r == tableget(code), "Wrong source file")
            for n, p in enumerate(r["paths"]):
                require(
                    sha(ROOT / p) == r["sha"][n]
                    and sha(W / "input" / code / f"{n}.wav") == r["listen"][n],
                    "Source drift",
                )
            for m in "AB":
                p = target(m, code)
                if p.with_suffix(".lock").exists() or (m == "A" and "pilot" in r):
                    ts = materialize(code, m)
                    state["completed"][m] = {
                        "path": str(p.relative_to(W)),
                        "sha256": sha(p),
                        "turns": len(ts),
                        "intervals": r["bounds"],
                    }
                else:
                    state["missing"][m] = r["bounds"]
            if not state["missing"]:
                cp = W / "compare" / (code + ".json")
                if refresh and not cp.exists():
                    compare(code)
                if cp.exists():
                    d = read(cp)
                    require(
                        d["record"] == r
                        and d["locks"] == [sha(target(m, code)) for m in "AB"],
                        "Altered comparison",
                    )
                    state["completed"]["compare"] = {
                        "path": str(cp.relative_to(W)),
                        "sha256": sha(cp),
                        "intervals": r["bounds"],
                    }
                    p = W / "final" / (code + ".json")
                    if p.with_suffix(".lock").exists():
                        _, f = check_one(r)
                        state["completed"]["propose"] = {
                            "path": str(p.relative_to(W)),
                            "sha256": sha(p),
                            "intervals": r["bounds"],
                            "turns": len(f["turns"]),
                        }
        except (KeyError, ValueError, TypeError, IndexError, OSError) as exc:
            state["errors"].append(str(exc)[:150])
        state["next"] = (
            "repair"
            if state["errors"]
            else next(
                (
                    stage
                    for stage in ["A", "B", "compare", "propose"]
                    if stage not in state["completed"]
                ),
                "owner",
            )
        )
        result.append(state)
    save(W / "progress.json", {"version": VER, "records": result}, False)
    for k in ("A", "B", "compare", "propose"):
        pending = [s["code"] for s in result if k not in s["completed"]]
        print(k, len(result) - len(pending), "pending", ",".join(pending))
    errors = [(s["code"], s["errors"]) for s in result if s["errors"]]
    if errors:
        raise ValueError(errors)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--refresh", action="store_true")
    audit(p.parse_args().refresh)
