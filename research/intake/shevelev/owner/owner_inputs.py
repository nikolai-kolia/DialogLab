"""Read the pinned private package. No migration of native editor records."""

import io
import itertools
import json
import sqlite3
import subprocess
import sys
import wave
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "full"))
import capture
from align_full import norm, server
from capture import (
    BASE,
    ROOT,
    W,
    decode_checked,
    digest,
    enc,
    read,
    require,
    sha,
)
from import_qc import valid_copy

sys.path.insert(0, str(ROOT / "research/annotation/portal"))
import transfer

catalog = capture.catalog
check_wav = transfer.check_wav

HOME = ROOT / "private/S2-owner-review"
IN = HOME / "incoming"
OUT = HOME / "results"
LOCK = "425910d32454e8c31eca203fac7b2e768a14010edbce3ec07d644099e44edc44"
SEAL = "dccfc29c3c4772d85971203ce77d84b895924f6ff356cce279defc5a227b1f33"
DEL = W / "delivery" / LOCK[:12]
QUICK = "DialogLab-9_recovered.json"


def identity(f, mp, q, h):
    require(
        f["lock"]
        == q["lock"]
        == mp["lock"]
        == h["lock"]
        == LOCK
        == digest(enc({k: v for k, v in f.items() if k != "lock"})),
        "lock",
    )
    require(
        f["method"] == mp["method"] == q["version"] == "dl-full-1"
        and not f["missing"]
        and f["format"] == "DialogLab-full-machine-1",
        "method",
    )
    require(
        q["format"] == "DialogLab-quick-questions-recovered-1"
        and h["format"] == "DialogLab-reference-1"
        and q["blind"] is q["humanQC"] is q["assessment"]["appliedToCorpus"] is False,
        "source status",
    )


def unbox():
    require(sha(IN / "SHA256SUMS.txt") == SEAL, "package version")
    for line in (IN / "SHA256SUMS.txt").read_text().splitlines():
        checksum, name = line.split("  ")
        require(sha(IN / name) == checksum, "package changed")
    mp, q, h = [
        read(IN / "private" / p) for p in ("mapping.json", QUICK, "reference.json")
    ]
    for k, v in mp["expected_sha256"].items():
        path = (DEL if k.startswith("Full/") else DEL.parent) / k
        if k.startswith("Full/") or path.exists():
            require(sha(path) == v, "release SHA")
    f = read(DEL / "Full/machine.json")
    identity(f, mp, q, h)
    require(
        f["intake"] == sha(BASE / "receipt.json")
        and sha(BASE / "metadata/manifest.json") == f["manifest"],
        "receipt",
    )
    require(
        sha(ROOT / "data/raw/shevelev_delivery/DialogLab_Shevelev_Audio.zip")
        == read(BASE / "receipt.json")["audio_archive_sha256"]
        == mp["source_audio_archive_sha256"],
        "FLAC archive",
    )
    return f, mp, q, h


def match(r, x, lock=LOCK):
    require(
        (r["code"], r["id"], r["group"], r["sha"])
        == (x["code"], x["call_id"], x["case_group"], [x["source_flac_sha256"]]),
        "call",
    )
    sample = digest((lock + r["code"]).encode())[:10]
    require(sample == x.get("sample", x.get("planned_reference_sample")), "sample")
    refs = [w for w in r["windows"] if w.get("reference")]
    require(len(refs) == 1, "reference")
    return refs[0]


def join_card(r, x, c, raw):
    ref = match(r, x)
    require(
        c["code"] == r["code"]
        and c["keys"] == x["window_keys"]
        and c["id"] == x["card_id"]
        and c["part"] == x["part"],
        "identity",
    )
    require(
        type(c["index"]) is int
        and 0 <= c["index"] < len(c["opts"])
        and c["opts"][c["index"]] == c["answer"]
        and c["short"] is c["full"] is None,
        "answer",
    )
    ws = {w["key"]: w for w in r["windows"]}
    require(len(ws) == len(r["windows"]) and set(c["keys"]) <= ws.keys(), "window")
    target = [ws[k] for k in c["keys"]]
    nums = [w["n"] for w in target]
    require(
        nums == list(range(nums[0], nums[-1] + 1))
        and all(
            w["key"] == f"{r['code']}-{w['n']}"
            and w["part"] == x["part"]
            and w["decision"]["question"]
            for w in target
        ),
        "parts",
    )
    require(all(i["end"] == j["start"] for i, j in itertools.pairwise(target)), "gap")
    found = [z for z in r["questions"] if z["refs"] == nums and z["part"] == x["part"]]
    require(len(found) == 1, "refs")
    z = found[0]
    require(
        [c["start"], c["end"]]
        == x["core_ms"]
        == [z["start"], z["end"]]
        == [target[0]["start"], target[-1]["end"]],
        "core",
    )
    rows = sorted({n for w in target for n in w["rows"]})
    require(
        rows
        == z["rows"]
        == [
            t["n"]
            for t in r["turns"]
            if t["part"] == x["part"]
            and t["start"] < c["end"]
            and t["end"] > c["start"]
        ],
        "turns",
    )
    a, b = c["audioStart"], c["audioEnd"]
    lo, hi = r["bounds"][c["part"] - 1]
    require(
        lo <= a < b <= hi
        and [a, b]
        == x["context_ms"]
        == [target[0]["listen"][0], target[-1]["listen"][1]],
        "context",
    )
    require(
        [a + u for u in c["focus"]] == x["focus_ms"] == c["focusInSourceMs"]
        and 0 <= c["focus"][0] < c["focus"][1] <= b - a,
        "focus",
    )
    leak = max(0, min(ref["end"], b) - max(ref["start"], a))
    require(
        c["reservedSample"] == x["planned_reference_sample"]
        and leak == x["context_intersection_with_planned_reference_ms"]
        and (leak > 0) is c["overlap"],
        "exposure",
    )
    require(digest(raw[32 * a : 32 * b]) == c["pcmSha256"], "clip pcm")
    return rows


def compare_reference(r, x, answer):
    ref = match(r, x)
    lo, hi = x["bounds_ms"]
    require(
        (ref["key"], ref["start"], ref["end"], ref["part"])
        == (x["window_key"], lo, hi, x["part"]),
        "pilot window",
    )
    rows = []
    for line in answer.splitlines():
        a, b, who, role, s = line.split(" | ", 4)
        a, b = round(float(a) * 1000), round(float(b) * 1000)
        require(lo <= a < b <= hi and s.strip(), "absolute intervals")
        rows.append({"start": a, "end": b, "speaker": who, "role": role, "text": s})
    require(len(rows) == x["lines"], "lines")

    def flatten(rows):
        return [v for t in rows for v in norm(t["text"])]

    result = {"mapping": x, "primary": rows}
    for ver, key in [("A", "A"), ("M", "turns")]:
        cand = [
            t
            for t in r[key]
            if t["part"] == x["part"] and t["start"] < hi and lo < t["end"]
        ]
        links = [
            {
                "line": j,
                "intersections_ms": [
                    [t["n"], min(t["end"], u["end"]) - max(t["start"], u["start"])]
                    for t in cand
                    if t["start"] < u["end"] and u["start"] < t["end"]
                ],
            }
            for j, u in enumerate(rows)
        ]
        a, b = flatten(rows), flatten(cand)
        diff = [
            {"op": op, "primary": a[i:j], "machine": b[k:l]}
            for op, i, j, k, l in SequenceMatcher(
                None, a, b, autojunk=False
            ).get_opcodes()
            if op != "equal"
        ]
        result[ver] = {
            "rows": cand,
            "links": links,
            "boundary": [t["n"] for t in cand if t["start"] < lo or t["end"] > hi],
            "changes": diff,
            "primary_tokens": len(a),
            "machine_tokens": len(b),
        }
    return result


def verify_source(r, meta, rows, edits):
    cid = r["id"]
    require(all(r[k] == meta[k] for k in meta if k not in ("old", "paths")), "catalog")
    require(sha(ROOT / meta["old"]) == r["oldsha"], "ASR")
    if r["kind"] == "calibration":
        return None, None
    path = ROOT / meta["paths"][0]
    decode_checked(path, rows[cid], edits[cid])
    raw = bytearray()
    for a, b in r["frames"]:
        raw += subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(path),
                "-af",
                f"atrim=start_sample={a}:end_sample={b},aresample=16000",
                "-ac",
                "1",
                "-f",
                "s16le",
                "-",
            ]
        )
        end = round(b * 16000 / r["hz"])
        require(abs(len(raw) // 2 - end) <= 1, "frame")
        del raw[2 * end :]
    wav = W / "input" / r["code"] / "0.wav"
    media = DEL / r["media"]["path"]
    require(
        sha(wav) == r["listen"][0]
        and sha(media) == r["media"]["sha256"]
        and digest(raw) == r["media"]["pcm16_sha256"],
        "listening SHA",
    )
    with wave.open(str(wav)) as w:
        require(
            w.getparams()[:3] == (1, 2, 16000) and w.readframes(w.getnframes()) == raw,
            "listening PCM",
        )
    require(
        subprocess.check_output(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(media), "-f", "s16le", "-"]
        )
        == raw,
        "delivery PCM",
    )
    source, _ = server.load_source(
        BASE, sha(BASE / "receipt.json"), rows[cid], edits[cid]
    )
    require(source["analysis_sha256"] == r["oldsha"], "analysis")
    server.validate(r["qc"], source)
    return bytes(raw), source


def candidate(raw, masks, duration):
    out = bytearray(raw)
    for a, b in masks:
        require(0 <= a < b and b * 32 <= len(raw), "mask bounds")
        out[a * 32 : b * 32] = bytes((b - a) * 32)
    dest = io.BytesIO()
    with wave.open(dest, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(out)
    with wave.open(io.BytesIO(dest.getvalue())) as w:
        require(
            w.getparams()[:3] == (1, 2, 16000)
            and abs(w.getnframes() - duration * 16000) <= 1.00001,
            "WAV",
        )
        d = w.readframes(w.getnframes())
    p = 0
    for a, b in masks:
        require(
            p <= 32 * a
            and raw[p : 32 * a] == d[p : 32 * a]
            and not any(d[a * 32 : b * 32]),
            "mask PCM",
        )
        p = b * 32
    require(raw[p:] == d[p:], "tail")
    return dest.getvalue()


def audit_returns(f, paths):
    index = {r["oldsha"]: r for r in f["records"] if r["oldsha"]}
    reports = []
    for p in sorted(set(paths)):
        snap = {"sha": sha(p), "versions": []}
        if p.suffix == ".sqlite3":
            require(
                not Path(str(p) + "-wal").exists(),
                "Active QC history. Use a consistent snapshot",
            )
            with sqlite3.connect(
                p.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
            ) as db:
                for key, rev, parts in db.execute(
                    "SELECT source, rev, parts FROM revisions ORDER BY source, rev"
                ):
                    r = index.get(key)
                    snap["versions"].append(
                        {
                            "code": r["code"] if r else None,
                            "revision": rev,
                            "changed": not r or r["qc"] != json.loads(parts),
                        }
                    )
        else:
            doc = valid_copy(p.read_bytes(), f)
            rec = {r["code"]: r for r in index.values()}
            for k, t in doc["edits"].items():
                code, n = k.split("/")
                snap["versions"].append(
                    {
                        "code": code,
                        "turn": int(n),
                        "fields": [
                            a for a in t if rec[code]["turns"][int(n)][a] != t[a]
                        ],
                    }
                )
            snap["marks"] = doc["marks"]
        reports.append(snap)
    return reports


def guard(reports):
    require(
        not any(s["versions"] or s.get("marks") for s in reports),
        "Human return detected. Separate reconciliation required",
    )
