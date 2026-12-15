"""Private, resumable preparation and independent audio passes. No text side channels."""

import base64
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent))
from intake import decode_checked, load_batch, require, sha

DATA = ROOT / "research/data"
W = ROOT / "private/S2-audio-full"
BASE = ROOT / "data/raw/shevelev/733becf48a94cd75661a1073"
PILOT = ROOT / "private/S2-audio-astra"
VER = "dl-full-1"
LOCK = "bc438485445c40b7295d24f7a6ef2792946d088ce51f107cc7372e67a052241a"


def read(p):
    return json.loads(p.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def enc(o):
    return json.dumps(
        o, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def save(path, o, lock=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = enc(o)
    if path.exists() and lock:
        require(path.read_bytes() == data, "Version conflict " + path.name)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as t:
        t.write(data)
    os.replace(t.name, path)


def log(rec, action, path=None, **extra):
    item = dict(
        id=rec["id"],
        source=rec["sha"],
        method=VER,
        utc_host=datetime.now(UTC).isoformat(),
        action=action,
        **extra,
    )
    if path:
        item.update(path=str(path.relative_to(W)), sha256=sha(path))
    with (W / "journal.jsonl").open("ab") as out:
        out.write(enc(item) + b"\n")


def catalog():
    receipt, rows, edits = load_batch(BASE)
    public = read(DATA / "shevelev_manifest.json")
    delivery = read(DATA / "shevelev_delivery_receipt.json")
    require(
        sha(BASE / "receipt.json") == delivery["intake_receipt_sha256"]
        and receipt["audio_archive_sha256"]
        == delivery["archive_sha256"]
        == public["delivery"]["audio_archive_sha256"],
        "Receipt",
    )
    pub = {r["call_id"]: r for r in public["records"]}
    with (DATA / "shevelev_quality.csv").open() as f:
        quality = list(csv.DictReader(f))
    require(
        len(pub)
        == len(public["records"])
        == len(quality)
        == len(rows)
        == len(edits)
        == 48
        and set(pub)
        == set(rows)
        == set(receipt["checked_ids"])
        == {r["call_id"] for r in quality},
        "ID mismatch",
    )
    for r in quality:
        require(
            r["case_group"] == pub[r["call_id"]]["case_group"]
            and r["technical_pass"] == "True",
            "quality",
        )
    ib = {
        r["id"]: r for r in read(DATA / "data_manifest.json")["pilot"]["conversations"]
    }
    with (HERE / "batches.csv").open() as f:
        batches = list(csv.DictReader(f))
    require(
        len(batches) == 53 and {b["call_id"] for b in batches} == set(pub) | set(ib),
        "Unexpected batch",
    )
    table = {}
    for i, b in enumerate(batches):
        k = b["call_id"]
        rec = {
            "id": k,
            "batch": b["batch"],
            "code": f"T{i:02d}",
            "kind": "calibration" if k in ib else pub[k]["kind"],
        }
        if k not in ib:
            r = rows[k]
            p = pub[k]
            require(
                all(
                    r[f] == p[f]
                    for f in (
                        "case_group",
                        "pcm_sha256",
                        "sha256",
                        "sample_rate_hz",
                        "n_frames",
                        "channels",
                        "duration_s",
                    )
                ),
                "record",
            )
            hz = r["sample_rate_hz"]
            parts = []
            for e, h in zip(edits[k], p["segments"], strict=True):
                a = int(e["clip_start_frame"])
                z = int(e["clip_end_frame_exclusive"])
                require(
                    [a, z] == h["clip_frames"]
                    and h["pcm_sha256"] == e["pcm_sha256"]
                    and int(e["segment"]) == h["part"]
                    and a == (parts[-1][1] if parts else 0)
                    and z > a,
                    "edit",
                )
                parts.append([a, z])
            require(z == r["n_frames"], "end")
            rec.update(
                paths=[str((BASE / r["path"]).relative_to(ROOT))],
                sha=[r["sha256"]],
                pcm=[r["pcm_sha256"]],
                frames=parts,
                hz=hz,
                group=r["case_group"],
                excluded=p["acoustic_policy"] == "exclude_rate_pauses_pitch",
                old=ROOT.joinpath(
                    "data/interim/shevelev", BASE.name, "analysis", k + ".json"
                )
                .relative_to(ROOT)
                .as_posix(),
            )
        else:
            r = ib[k]
            paths = []
            hashes = []
            pcm = []
            for ch in r["audio"]:
                path = ROOT / ch["path"]
                require(sha(path) == ch["sha256"], "IB checksum")
                with wave.open(str(path)) as f:
                    require(
                        f.getparams()[0:3] == (1, 2, 16000)
                        and f.getnframes() == round(16000 * r["duration_s"]),
                        "IB format",
                    )
                    pcm.append(digest(f.readframes(f.getnframes())))
                paths.append(str(path.relative_to(ROOT)))
                hashes.append(ch["sha256"])
            require(len(paths) == 2 and len(set(hashes)) == 2, "IB channels")
            rec.update(
                paths=paths,
                sha=hashes,
                pcm=pcm,
                frames=[[0, round(r["duration_s"] * 16000)]],
                hz=16000,
                group=k,
                excluded=False,
                old=r["asr_path"],
            )
        rec["bounds"] = [
            [round(1000 * a / rec["hz"]), round(1000 * z / rec["hz"])]
            for a, z in rec["frames"]
        ]
        require(
            abs(rec["bounds"][-1][-1] - float(b["duration_s"]) * 1000) <= 5.01,
            "duration " + k,
        )
        table[rec["code"]] = rec
    return table, rows, edits


def wavebytes(data):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(data)
    return stream.getvalue()


def prepare():
    W.mkdir(exist_ok=True, parents=True)
    table, rows, edits = catalog()
    hashes = read(PILOT / "blind.sha256.json")
    require(sha(PILOT / "blind.sha256.json") == LOCK, "Pilot lock")
    expected = {
        d["call_id"]: d["analysis_sha256"]
        for d in read(DATA / "shevelev_signal_summary.json")
    }
    expected.update(
        {
            r["id"]: r["asr_sha256"]
            for r in read(DATA / "data_manifest.json")["pilot"]["conversations"]
        }
    )
    for code, r in table.items():
        cid = r["id"]
        d = W / "input" / code
        d.mkdir(exist_ok=True, parents=True)
        if r["kind"] != "calibration":
            decode_checked(ROOT / r["paths"][0], rows[cid], edits[cid])
        r["oldsha"] = expected[cid] if (ROOT / r["old"]).exists() else None
        if r["oldsha"]:
            require(sha(ROOT / r["old"]) == r["oldsha"], "Changed analysis")
        if r["batch"] == "P0":
            p = PILOT / "blind" / (cid + ".json")
            require(
                sha(p) == hashes[p.name] and read(p)["source_sha256"] == r["sha"][0],
                "Pilot mismatch",
            )
            r["pilot"] = sha(p)
        r["listen"] = []
        for ch, path in enumerate(r["paths"]):
            dest = d / f"{ch}.wav"
            if r["kind"] == "calibration":
                if not dest.exists():
                    shutil.copyfile(ROOT / path, dest)
                require(sha(dest) == r["sha"][ch], "IB mismatch")
            else:
                raw = bytearray()
                for a, b in r["frames"]:
                    raw += subprocess.check_output(
                        [
                            "ffmpeg",
                            "-nostdin",
                            "-v",
                            "error",
                            "-i",
                            str(ROOT / path),
                            "-af",
                            f"atrim=start_sample={a}:end_sample={b},aresample=16000",
                            "-ac",
                            "1",
                            "-f",
                            "s16le",
                            "-",
                        ]
                    )
                    require(
                        abs(len(raw) // 2 - round(b * 16000 / r["hz"])) <= 1,
                        "PCM boundary",
                    )
                    del raw[2 * round(b * 16000 / r["hz"]) :]
                if not dest.exists():
                    dest.write_bytes(wavebytes(raw))
                require(sha(dest) == digest(wavebytes(raw)), "PCM changed")
            r["listen"].append(sha(dest))
        save(d / "record.json", r)
        log(r, "input", d / "record.json", intervals=r["bounds"], next="A/B")
        print(code, end=" ", flush=True)
    save(W / "index.json", table)
    print("OK")


def tableget(code):
    return read(W / "input" / code / "record.json")


def plan(code, mode):
    r = tableget(code)
    clips = []
    for i, (a, b) in enumerate(r["bounds"]):
        first = a
        while first < b:
            last = min(b, first + (16000 if mode == "A" else 15000))
            if b - last < 2500:
                last = b
            for ch in range(len(r["paths"])):
                clips.append([i + 1, first, last, ch])
            if last == b:
                break
            first = last - 1500
    return clips


def get(r, ch, start, end):
    f = W / "input" / r["code"] / f"{ch}.wav"
    with wave.open(str(f)) as s:
        s.setpos(start * 16)
        data = s.readframes((end - start) * 16)
    return wavebytes(data)


def target(mode, code):
    return W / mode / (code + ".json")


def emit(mode, code, num):
    r = tableget(code)
    _i, a, b, ch = plan(code, mode)[num]
    data = get(r, ch, a, b)
    sys.stdout.write(base64.b64encode(data).decode())


def receipt(mode, code, num):
    r = tableget(code)
    i, a, b, ch = plan(code, mode)[num]
    save(
        W / "receipts" / mode / code / f"{num}.json",
        {"clip": [i, a, b, ch], "sha": digest(get(r, ch, a, b))},
        lock=False,
    )


def lock(mode, code, lines):
    r = tableget(code)
    require(not (mode == "A" and "pilot" in r), "Locked pilot")
    path = target(mode, code)
    if path.exists():
        raise ValueError("Already committed")
    clips = plan(code, mode)
    evidence = []
    for n, (i, a, b, ch) in enumerate(clips):
        ev = read(W / "receipts" / mode / code / f"{n}.json")
        require(
            ev["clip"] == [i, a, b, ch] and ev["sha"] == digest(get(r, ch, a, b)),
            "Receipt",
        )
        evidence.append(ev)
    turns = []
    for ln, s in enumerate(lines.strip().splitlines(), 1):
        if not s.strip():
            continue
        match = re.fullmatch(
            r"(\d+(?:\.\d+)?)[-– ](\d+(?:\.\d+)?)\s+([A-Z])([PKOU])([?!~+*#^]*)\s+(.+)",
            s.strip(),
        )
        require(match is not None, f"Line {ln}: start-end AS text (use P/K/O/U)")
        a, b, v, role, flags, words = match.groups()
        a, b = [round(1000 * float(x)) for x in (a, b)]
        candidates = [m + 1 for m, (x, y) in enumerate(r["bounds"]) if x <= a < b <= y]
        require(len(candidates) == 1, f"Out of bounds line {ln} {a}-{b}")
        if len(r["paths"]) == 2:
            require(v in "AB", "IB A=channel0 B=channel1")
        turns.append(
            {
                "part": candidates[0],
                "start": a,
                "end": b,
                "speaker": v,
                "role": {"P": "seller", "K": "client", "O": "other", "U": "unknown"}[
                    role
                ],
                "text": words,
                "flags": [
                    f
                    for t, f in zip(
                        "?!~+*#^",
                        [
                            "unclear",
                            "pii",
                            "noise",
                            "overlap",
                            "edit",
                            "masked",
                            "music",
                        ],
                        strict=True,
                    )
                    if t in flags
                ],
            }
        )
    require(
        {t["part"] for t in turns} == set(range(1, len(r["bounds"]) + 1)),
        "Missing part",
    )
    turns.sort(key=lambda t: (t["part"], t["start"]))
    require(
        len({(t["start"], t["end"], t["speaker"], t["text"]) for t in turns})
        == len(turns),
        "Duplicate",
    )
    save(
        path,
        {
            "code": code,
            "id": r["id"],
            "group": r["group"],
            "source": r["sha"],
            "version": VER,
            "mode": mode,
            "method": "session_native_audio",
            "model_build": None,
            "timing": "approximate_ms",
            "clips": evidence,
            "turns": turns,
        },
    )
    save(path.with_suffix(".lock"), {"sha": sha(path)})
    log(r, mode, path, intervals=r["bounds"], next="compare_after_both")
    print(code, len(turns), sha(path))


if __name__ == "__main__":
    os.umask(0o077)
    cmd, *args = sys.argv[1:]
    if cmd == "prepare":
        prepare()
    else:
        mode, code, *extra = args
        require(mode in ["A", "B"] and re.fullmatch("T[0-9]{2}", code), "Args")
        try:
            if cmd == "plan":
                print(json.dumps(plan(code, mode)))
            elif cmd == "read":
                emit(mode, code, int(extra[0]))
            elif cmd == "heard":
                receipt(mode, code, int(extra[0]))
            elif cmd == "save":
                lock(mode, code, sys.stdin.read())
        except Exception as e:
            log(
                tableget(code), "error", step=mode, error=type(e).__name__, next="retry"
            )
            raise
