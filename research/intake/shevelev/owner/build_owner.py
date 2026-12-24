"""Reproduce the private owner branch one sealed record at a time."""

import argparse
import csv
import io
import os
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from owner_inputs import (
    HOME,
    IN,
    LOCK,
    OUT,
    QUICK,
    ROOT,
    SEAL,
    audit_returns,
    candidate,
    catalog,
    check_wav,
    compare_reference,
    digest,
    enc,
    guard,
    join_card,
    read,
    require,
    sha,
    unbox,
    verify_source,
)
from owner_review import derivative, risk_words

LISTENED = "ab6837ac932ae152def1f0ad7ac221ee593a19b9b692d3af12154b9c58a51a35"


def emit(path, raw):
    if path.exists():
        require(
            sha(path) == digest(raw),
            "Existing artefact differs. Use a fresh --output inside private",
        )
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        f = Path(tmp) / "write"
        with f.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(f, path)


def commit(folder, files):
    hashes = {k: digest(raw) for k, raw in files.items()}
    for k, data in files.items():
        emit(folder / k, data)
    emit(folder / "done.json", enc(hashes))
    return digest(enc(hashes))


def commit_record(folder, files, duration):
    if "candidate.wav" in files:
        path = folder / "candidate.wav"
        wav = files["candidate.wav"]
        emit(path, wav)
        check_wav(path, duration)
        decoded = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-f", "s16le", "-"]
        )
        require(decoded == wav[44:], "independent decode")
    return commit(folder, files)


def table(rows):
    f = io.StringIO()
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode("utf-8-sig")


def registry(r, record):
    tag = r["kind"]
    active = tag == "calls"
    masks = record.get("masks", [])
    wins = record.get("windows", [])
    turns = record.get("turns", r["turns"])
    voices = {t["speaker"] for t in turns if t["speaker"] != "U"}
    uncertain = sum(
        t["role"] == "unknown" and bool(t["norm"] or t["speaker"] != "U") for t in turns
    )
    v = "provisional_after_QC" if active else tag + "_only"
    return {
        "code": r["code"],
        "id": r["id"],
        "group": r["group"],
        "source": tag,
        "sha256": "|".join(r["sha"]),
        "version": record.get("version", "dl-full-1"),
        "lock": LOCK,
        "available": True,
        "roles": "machine_only",
        "voices": len(voices),
        "unknown_role": uncertain,
        "turns": len(turns),
        "parts": len(r["bounds"]),
        "windows": len(r["windows"]),
        "seconds_ms": r["bounds"][-1][-1],
        "controls": sum(bool(w["control"]) for w in wins),
        "assisted": len(record.get("changes", [])),
        "masks": len(masks),
        "muted_ms": sum(b - a for a, b in masks),
        "hidden_rows": len(record.get("masked_turns", [])),
        "candidate_sha": record.get("wav_sha256", ""),
        "text": v,
        "semantic": v,
        "dialogue": "no_natural_timing" if r["excluded"] else v,
        "acoustic": "excluded_speed" if r["excluded"] else v,
        "exclude_ms": sum(
            b - a for a, b in record.get("analysis", {}).get("exclude_intervals", [])
        ),
        "restrictions": "|".join(sorted({k for w in wins for k in w["risks"]})),
        "qc": "pending",
        "rights": "hold",
        "admitted": False,
        "next": "review_copy_and_revision" if active else "keep_separate",
    }


def process(output=OUT, limit=53, dry=False, returns=()):
    f, mp, q, h = unbox()
    index, rows, edits = catalog()
    calls = f["records"]
    sh = [r for r in calls if r["kind"] == "calls"]
    windows = [w for r in sh for w in r["windows"]]
    require(
        len(index) == len(calls) == 53
        and [r["code"] for r in calls] == [f"T{n:02}" for n in range(53)]
        and len(sh) == 47
        and len({r["group"] for r in sh}) == 42
        and len(windows) == 380
        and sum(w["sample"] for w in windows) == 34,
        "baseline",
    )
    require(
        [r["id"] for r in sh[:2]] == ["w59VrNk4Ib0-07", "w59VrNk4Ib0-10"], "priorities"
    )
    paths = list(returns)
    for folder in (ROOT / "private", ROOT / "data/interim/shevelev"):
        for name in ("review.json", "revisions.sqlite3"):
            paths.extend(folder.rglob(name))
    revs = audit_returns(f, paths)
    if not dry:
        emit(output / "history" / (digest(enc(revs)) + ".json"), enc(revs))
    guard(revs)
    require(sha(HOME / "audition.json") == LISTENED, "Missing or changed replay log")
    evidence = read(HOME / "audition.json")
    require(evidence["lock"] == LOCK and evidence["human"] is False, "replay")
    require(
        sha(HOME / "followup.json")
        == "1645def65aa558677d71cb867190a0af868c7b339ed4575df7290895da1eb0a9",
        "followup",
    )
    follow = read(HOME / "followup.json")
    require(follow["lock"] == LOCK and not follow["human"], "replay lock")
    evidence["followup"] = follow
    for code, spans in follow["additional_masks"].items():
        evidence["mask"].setdefault(code, []).extend(spans)
    cards = {c["id"]: c for c in q["records"]}
    require(
        len(cards) == len(q["records"]) == len(mp["quick9"]) == 9
        and set(cards)
        == set(evidence["cards"])
        == {x["card_id"] for x in mp["quick9"]},
        "card set",
    )
    require(
        sorted(k for c in cards.values() for k in c["keys"])
        == sorted(w["key"] for w in windows if w["decision"]["question"]),
        "question set",
    )
    require(
        len({c["code"] for c in cards.values()}) == 8
        and sum(len(r["questions"]) for r in sh) == 9,
        "question calls",
    )
    rec = {r["code"]: r for r in calls}
    pilot = [
        compare_reference(rec[x["code"]], x, h["answers"][x["sample"]])
        for x in mp["reference_pilot"]
    ]
    exposure = []
    for r in calls:
        code = r["code"]
        w = next(w for w in r["windows"] if w.get("reference"))
        shared = sum(
            x["context_intersection_with_planned_reference_ms"]
            for x in mp["quick9"]
            if x["code"] == code
        )
        status = (
            "pilot_pre_hint"
            if any(p["mapping"]["code"] == code for p in pilot)
            else "overlap"
            if shared
            else "same_call"
            if any(c["code"] == code for c in cards.values())
            else "exposure_unknown"
        )
        exposure.append(
            {
                "code": code,
                "key": w["key"],
                "context_ms": shared,
                "status": status,
                "protected_test": False,
            }
        )
    primary = {k: v for k, v in q.items() if k != "assessment"}
    if not dry:
        commit(
            output / "inputs",
            {
                "primary.json": enc(primary),
                "assessment.json": enc(q["assessment"]),
                "reference.json": (IN / "private/reference.json").read_bytes(),
                "pilot_diff.json": enc(pilot),
                "exposure.csv": table(exposure),
                "audition.json": enc(evidence),
                "provenance.json": enc(
                    {
                        "package": SEAL,
                        "quick_sha256": sha(IN / "private" / QUICK),
                        "lock": LOCK,
                        "intake": f["intake"],
                        "manifest": f["manifest"],
                        "version": "owner-derived-1",
                    }
                ),
            },
        )
    words = risk_words(sh)
    log = []
    registry_rows = []
    done = {}
    risks = Counter()
    for r in calls[:limit]:
        code = r["code"]
        raw, src = verify_source(r, index[code], rows, edits)
        files = {}
        record = {}
        if r["kind"] == "calls":
            items = [
                (cards[x["card_id"]], join_card(r, x, cards[x["card_id"]], raw))
                for x in mp["quick9"]
                if x["code"] == code
            ]
            record, safe = derivative(r, raw, src, items, words, evidence)
            wav = candidate(raw, record["masks"], src["duration_s"])
            record["wav_sha256"] = digest(wav)
            record["input_pcm_sha256"] = digest(raw)
            files = {
                "candidate.wav": wav,
                "candidate.json": enc(safe),
                "record.json": enc(record),
            }
            for w in record["windows"]:
                risks.update(w["risks"])
            for c in record["changes"]:
                log.append(
                    {
                        "card": c["id"],
                        "received": c["received"],
                        "code": code,
                        "keys": "|".join(c["keys"]),
                        "rows": "|".join(map(str, c["rows"])),
                        "targets": "|".join(map(str, c["targets"])),
                        "interpretation": enc(c["interpretation"]).decode(),
                        "changed": c["applied"] != "interpretation",
                        "action": c["applied"],
                        "audio": c["sound"]["finding"],
                        "remaining": "|".join(c["uncertainty"])
                        or ("mask_QC" if c["applied"] == "redaction" else "none"),
                        "human_qc": False,
                    }
                )
        row = registry(r, record)
        registry_rows.append(row)
        files["audit.json"] = enc(row)
        if not dry:
            done[code] = commit_record(
                output / code, files, src["duration_s"] if record else None
            )
        print(code, "verified" if dry else "sealed", flush=True)
    if limit < 53:
        return
    log.sort(key=lambda t: t["card"])
    require(len(log) == 9 and sum(z["controls"] for z in registry_rows) == 34, "audit")
    stats = {
        "coverage": len(done) if not dry else len(registry_rows),
        "calls": len(sh),
        "windows": len(windows),
        "risks": dict(risks),
        "operations": dict(Counter(c["action"] for c in log)),
        "unresolved": sum(c["remaining"] not in ("none", "mask_QC") for c in log),
        "totals": {
            k: sum(z[k] for z in registry_rows[:47])
            for k in (
                "seconds_ms",
                "turns",
                "controls",
                "masks",
                "muted_ms",
                "hidden_rows",
                "unknown_role",
                "exclude_ms",
            )
        },
        "exposure": dict(Counter(x["status"] for x in exposure)),
        "admitted": 0,
    }
    if not dry:
        commit(
            output / "summary",
            {
                "coverage.json": enc(stats),
                "changes.csv": table(log),
                "registry.csv": table(registry_rows),
                "records.json": enc(done),
            },
        )
    print(enc(stats).decode())


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--limit", type=int, default=53)
    parser.add_argument("--return-file", type=Path, action="append", default=[])
    args = parser.parse_args()
    require(
        1 <= args.limit <= 53
        and args.output.resolve().is_relative_to(HOME.resolve())
        and args.output.resolve() != HOME.resolve(),
        "private output",
    )
    process(args.output, args.limit, args.dry_run, args.return_file)
