"""Build owner-only media and small return package; materialize no human decisions."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from align_full import SEED, materialize, norm, server
from capture import (
    BASE,
    HERE,
    ROOT,
    VER,
    W,
    catalog,
    digest,
    enc,
    read,
    require,
    save,
    sha,
    target,
)
from clarification import explain
from replay import load, patch, verify
from tails import endings
from timing import apply, gaps
from voices import paint

FORMAT = "DialogLab-full-machine-1"


def merge_time(spans):
    union = []
    for a, b in sorted(spans):
        if not union or a > union[-1][1]:
            union.append([a, b])
        else:
            union[-1][1] = max(union[-1][1], b)
    return sum(b - a for a, b in union)


def media(r, folder):
    if r["kind"] == "calibration":
        return None
    code = r["code"]
    f = W / "input" / code / "0.wav"
    cache = W / "listen" / f"{code}.flac"
    cache.parent.mkdir(exist_ok=True)
    if not cache.exists():
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(f),
                "-map_metadata",
                "-1",
                "-compression_level",
                "8",
                str(cache),
            ],
            check=True,
        )
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(cache), "-f", "s16le", "-"]
    )
    require(raw == f.read_bytes()[44:] and sha(f) == r["listen"][0], "Audio mismatch")
    dest = folder / "audio" / cache.name
    dest.parent.mkdir(exist_ok=True)
    shutil.copyfile(cache, dest)
    return {
        "path": "audio/" + cache.name,
        "sha256": sha(cache),
        "pcm16_sha256": digest(raw),
    }


def verify_overlays(r):
    code = r["code"]
    journal = [
        json.loads(line)
        for line in (W / "journal.jsonl").read_bytes().splitlines()
        if code.encode() in line
    ]
    paths = {
        e["path"]: e["sha256"]
        for e in journal
        if e["id"] == r["id"] and e["action"] in {"voice", "support", "clarify"}
    }
    actual = {
        str(p.relative_to(W)): sha(p)
        for folder in ("voices", "timing", "notes")
        for p in (W / folder).glob(f"{code}*.json")
    }
    require(paths == actual, "Missing or changed replay addendum")


def check_one(r):
    verify_overlays(r)
    code = r["code"]
    d = load(code)
    require(
        r == d["record"] == read(W / "input" / code / "record.json")
        and d["version"] == VER
        and d["seed"] == SEED,
        "Origin changed",
    )
    for ch, h in enumerate(r["sha"]):
        require(
            sha(ROOT / r["paths"][ch]) == h
            and sha(W / "input" / code / f"{ch}.wav") == r["listen"][ch],
            "Wrong source",
        )
    if r["oldsha"]:
        require(sha(ROOT / r["old"]) == r["oldsha"], "Changed analysis")
    for j, m in enumerate("AB"):
        turns = materialize(code, m)
        require(
            sha(target(m, code)) == d["locks"][j]
            and [dict(t, n=n, norm=norm(t["text"])) for n, t in enumerate(turns)]
            == d[m],
            "Changed input",
        )
    path = W / "final" / (code + ".json")
    require(sha(path) == read(path.with_suffix(".lock"))["sha"], "Modified proposal")
    f = read(path)
    require(
        f["version"] == VER
        and f["source"] == r["sha"]
        and f["id"] == r["id"]
        and f["code"] == code
        and f["compare"] == sha(W / "compare" / (code + ".json")),
        "Proposal mismatch",
    )
    require(patch(d, f["changes"]) == f["turns"], "Decision history")
    verify(code, range(len(d["windows"])))
    require(
        len(f["actions"]) == len(d["windows"])
        and [w["n"] for w in d["windows"]] == list(range(len(d["windows"]))),
        "Window count",
    )
    for i, (a, b) in enumerate(r["bounds"], 1):
        right = a
        for w in d["windows"]:
            if w["part"] == i:
                require(
                    w["start"] == right < w["end"] <= b, "Missing or duplicate window"
                )
                right = w["end"]
        require(right == b, "Tail")
    for w in d["windows"]:
        a, b = r["bounds"][w["part"] - 1]
        require(
            w["listen"] == [max(a, w["start"] - 2500), min(b, w["end"] + 2500)],
            "Context",
        )
    require(sum(bool(w.get("reference")) for w in d["windows"]) == 1, "Reference")
    return d, f


def rank(w):
    severity = {
        "negative": 80,
        "commitment": 78,
        "number": 76,
        "role": 74,
        "missing": 70,
        "extra": 55,
        "gap": 54,
        "pii": 48,
        "splice": 46,
        "masked": 40,
        "overlap": 35,
        "unclear": 30,
        "words": 20,
    }
    return max([severity.get(q, 5) for q in w["risks"]] + [0])


def release_one(r, d, f, folder, rows, edits):
    code = r["code"]
    cid = r["id"]
    ts, ledger = apply(r, f["turns"])
    questions = []
    voice_edits = []
    if r["kind"] == "calibration":
        ts, voice_edits = paint(r, ts)
    require(not list(gaps(r, ts)), "Inspect quiet intervals " + code)
    media_info = media(r, folder)
    for w, a in zip(d["windows"], f["actions"], strict=True):
        require(w["key"] == a["refs"] and w["n"] == a["n"], "Bad decision link")
        w["decision"] = explain(r, a)
        w["rank"] = rank(w)
        w["rows"] = [
            t["n"]
            for t in ts
            if t["part"] == w["part"]
            and t["start"] < w["end"]
            and w["start"] < t["end"]
        ]
        if a["question"]:
            prev = questions[-1] if questions else None
            if (
                prev
                and prev["part"] == w["part"]
                and prev["end"] == w["start"]
                and (
                    set(prev["rows"]) & set(w["rows"]) or prev["reason"] == a["reason"]
                )
            ):
                prev["refs"].append(w["n"])
                prev["end"] = w["end"]
                prev["rows"] = sorted(set(prev["rows"]) | set(w["rows"]))
                prev["rank"] = max(prev["rank"], w["rank"])
            else:
                questions.append(
                    {
                        "part": w["part"],
                        "start": w["start"],
                        "end": w["end"],
                        "refs": [w["n"]],
                        "rank": w["rank"],
                        "rows": w["rows"],
                        "reason": a["reason"],
                    }
                )
    draft = None
    if r["kind"] != "calibration" and r["oldsha"]:
        source, draft = server.load_source(
            BASE, sha(BASE / "receipt.json"), rows[cid], edits[cid]
        )
        for p in draft:
            p["turns"] = [
                {
                    **{k: t[k] for k in ("start", "end", "role", "text")},
                    "flags": sorted(set(t["flags"]) & server.qc.FLAGS),
                }
                for t in ts
                if t["part"] == p["number"]
            ]
        server.validate(draft, source)
    public = {k: v for k, v in r.items() if k not in ("paths", "old")}
    return dict(
        **public,
        support=ledger,
        replay_changes=f["changes"],
        initial_method="astra-blind-1" if "pilot" in r else "session_native_audio",
        voice_edits=voice_edits,
        locks=d["locks"],
        proposal_sha=sha(W / "final" / (code + ".json")),
        media=media_info,
        turns=ts,
        windows=d["windows"],
        questions=questions,
        A=d["A"],
        B=d["B"],
        H=d["H"],
        voice_maps=d["maps"],
        qc=draft,
    )


def package(items, stage, missing):
    for r, info, _ in endings():
        require(
            read(W / "tails" / f"{r['code']}_{info['channel']}.json") == info
            and not info["nonzero"],
            "Unaudited fractional tail",
        )
    obj = {
        "format": FORMAT,
        "method": VER,
        "model_build": None,
        "seed": SEED,
        "origin": "native_audio",
        "records": items,
        "missing": missing,
        "batch": BASE.name,
        "manifest": sha(BASE / "metadata/manifest.json"),
        "intake": sha(BASE / "receipt.json"),
        "version_time": "approximate_ms",
    }
    stamp = digest(enc(obj))
    doc = dict(lock=stamp, **obj)
    save(stage / "Full/machine.json", doc)
    save(
        stage / "Full/proposed.json",
        {
            "lock": stamp,
            "method": VER,
            "records": [
                {
                    k: v
                    for k, v in r.items()
                    if k
                    not in ("windows", "questions", "A", "B", "H", "qc", "voice_maps")
                }
                for r in items
            ],
        },
    )
    save(
        stage / "Full/differences.json",
        {
            "lock": stamp,
            "records": [
                {
                    k: r[k]
                    for k in (
                        "code",
                        "id",
                        "sha",
                        "locks",
                        "A",
                        "B",
                        "H",
                        "windows",
                        "voice_maps",
                        "questions",
                        "support",
                        "replay_changes",
                        "voice_edits",
                    )
                }
                for r in items
            ],
        },
    )
    save(
        stage / "Full/checksums.json",
        {
            p.name: sha(p)
            for p in (stage / "Full").glob("*.json")
            if p.name != "checksums.json"
        },
    )
    for file in ("import_qc.py", "README_RU.md"):
        shutil.copyfile(HERE / file, stage / "Full" / file)
    (stage / "FullQC.bat").write_bytes(
        (HERE / "FullQC.bat").read_text().replace("\n", "\r\n").encode()
    )
    reference = []
    for r in items:
        w = next(w for w in r["windows"] if w.get("reference"))
        reference.append(
            {
                "code": r["code"],
                "sample": digest((stamp + r["code"]).encode())[:10],
                "start": w["start"],
                "end": w["end"],
                "media": r["media"],
                "sha": r["sha"],
            }
        )
    reference.sort(key=lambda t: t["sample"])
    for file, data in [
        ("start.html", {}),
        ("index.html", doc),
        ("reference.html", {"lock": stamp, "reference": reference}),
    ]:
        html = (
            (HERE / file)
            .read_text()
            .replace("/*CSS*/", (HERE / "style.css").read_text())
            .replace(
                "/*JS*/",
                ""
                if file == "start.html"
                else (HERE / (Path(file).stem + ".js")).read_text(),
            )
            .replace("/*JSON*/", enc(data).decode().replace("<", "\\u003c"))
        )
        (stage / file).write_text(html, encoding="utf-8")
    return stamp


def writezip(src, filename, with_audio):
    with zipfile.ZipFile(filename, "w") as archive:
        for path in sorted(src.rglob("*")):
            if not path.is_file():
                continue
            audio = path.suffix == ".flac"
            if audio and not with_audio:
                continue
            name = path.relative_to(src).as_posix()
            require(
                not (name.endswith((".wav", ".sqlite3", "review.json"))),
                "Unexpected file",
            )
            archive.writestr(
                zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)),
                path.read_bytes(),
                compress_type=zipfile.ZIP_STORED if audio else zipfile.ZIP_DEFLATED,
            )


def main(partial=False, only=None):
    if only and not partial:
        raise ValueError("Use --partial for a subset")
    index, rows, edits = catalog()
    stored = read(W / "index.json")
    require(list(index) == list(stored), "Catalog drift")
    for key, v in index.items():
        require(all(stored[key][k] == x for k, x in v.items()), "Source drift")
    if only:
        require(
            len(set(only)) == len(only) and set(only) <= set(stored),
            "Unexpected subset",
        )
    present = [
        code
        for code in stored
        if (not only or code in only) and (W / "final" / (code + ".lock")).is_file()
    ]
    missing = [r["id"] for code, r in stored.items() if code not in present]
    require(present and (partial or not missing), "Missing IDs " + str(missing))
    label = "partial" if partial else "delivery"
    out = W / label
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=W) as tmp:
        stage = Path(tmp)
        items = []
        for code in present:
            r = stored[code]
            d, f = check_one(r)
            items.append(release_one(r, d, f, stage, rows, edits))
        stamp = package(items, stage, missing)
        dest = out / stamp[:12]
        shutil.copytree(stage, dest, dirs_exist_ok=True)
        for media_flag, name in (
            (True, "DialogLab-Full.zip"),
            (False, "DialogLab-Data.zip"),
        ):
            writezip(stage, out / name, media_flag)
            print(name, (out / name).stat().st_size, sha(out / name))
        save(
            out / "release.json",
            {
                "lock": stamp,
                "count": len(items),
                "missing": missing,
                "files": {
                    n: sha(out / n)
                    for n in ("DialogLab-Full.zip", "DialogLab-Data.zip")
                },
            },
            False,
        )
        print(stamp, "records", len(present), "missing", len(missing))
    return dest


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--only", nargs="+")
    opts = parser.parse_args()
    main(opts.partial, opts.only)
