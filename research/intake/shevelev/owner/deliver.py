"""Assemble the private read-only report, QC add-on and separate WAV volumes."""

import argparse
import base64
import io
import os
import tempfile
import wave
import zipfile
from pathlib import Path

from build_owner import emit
from owner_inputs import HERE, HOME, LOCK, OUT, digest, enc, read, require, sha
from parts import add, split

DEST = HOME / "delivery"


def verified():
    summary = OUT / "summary"
    for folder in (summary, OUT / "inputs"):
        require(
            all(
                sha(folder / name) == hv
                for name, hv in read(folder / "done.json").items()
            ),
            "incomplete results",
        )
    idx = read(summary / "records.json")
    require(list(idx) == [f"T{n:02}" for n in range(53)], "inventory")
    for code, checksum in idx.items():
        p = OUT / code
        require(
            sha(p / "done.json") == checksum
            and all(sha(p / n) == h for n, h in read(p / "done.json").items()),
            "altered bundle",
        )
        if (p / "record.json").exists():
            rec = read(p / "record.json")
            require(
                rec["parent"] == LOCK
                and not rec["released"]
                and not rec["confirmations"]
                and rec["status"] == "pending"
                and rec["wav_sha256"] == sha(p / "candidate.wav"),
                "pending",
            )
            yield rec


def archive(name, files):
    with tempfile.TemporaryDirectory(dir=DEST) as tmp:
        path = Path(tmp) / name
        with zipfile.ZipFile(path, "x") as z:
            for k, v in sorted(files.items()):
                add(z, k, v.read_bytes() if isinstance(v, Path) else v)
        with zipfile.ZipFile(path) as z:
            require(z.testzip() is None, "CRC")
        emit(DEST / name, path.read_bytes())


def clip(path, a, b):
    f = io.BytesIO()
    with wave.open(str(path)) as src, wave.open(f, "wb") as target:
        src.setpos(16 * a)
        target.setparams((1, 2, 16000, 0, "NONE", ""))
        target.writeframes(src.readframes(16 * (b - a)))
    return base64.b64encode(f.getvalue()).decode()


def report(rr):
    records = {}
    queue = []
    for r in rr:
        code = r["code"]
        duration = r["bounds"][-1][1]
        records[code] = {
            "id": r["id"],
            "wav": r["wav_sha256"],
            "flac": r["media"]["sha256"],
            "end": duration,
        }

        def entry(
            scope,
            label,
            pair,
            note="",
            listen=None,
            *,
            duration=duration,
            code=code,
            r=r,
        ):
            a, b = pair
            start, end = listen or (max(0, a - 2600), min(duration, b + 2600))
            item = {
                "code": code,
                "kind": scope,
                "title": label,
                "a": a,
                "b": b,
                "left": start,
                "right": end,
                "note": note,
                "masks": [p for p in r["masks"] if p[0] < end and p[1] > start],
            }
            if scope in ("priority", "limits", "roles"):
                item["preview"] = clip(OUT / code / "candidate.wav", start, end)
            queue.append(item)

        for c in r["changes"]:
            if c["applied"] == "redaction":
                for a, b in r["masks"]:
                    if any(
                        r["turns"][n]["start"] < b and a < r["turns"][n]["end"]
                        for n in c["targets"]
                    ):
                        entry("priority", c["id"], [a, b])
            elif c["uncertainty"]:
                ts = [r["turns"][n] for n in c["targets"]]
                entry(
                    "limits",
                    c["id"],
                    [min(t["start"] for t in ts), max(t["end"] for t in ts)],
                    listen=c["sound"]["span"],
                )
        for a, b in r["masks"]:
            entry("masks", "Маска", [a, b])
        for w in r["windows"]:
            if "role" in w["risks"]:
                entry("roles", "Роль", w["span"])
            if w["control"]:
                entry("controls", "Контроль", w["span"])
        entry("calls", "Запись", [0, duration])
    stats = read(OUT / "summary/coverage.json")
    data = (
        enc({"records": records, "queue": queue, "stats": stats})
        .decode()
        .replace("<", r"\u003c")
    )
    html = (HERE / "report.html").read_text(encoding="utf-8")
    return html.replace("__OWNER_DATA__", data).encode()


def main(audio_only=False):
    os.umask(0o077)
    rr = list(verified())
    require(len(rr) == 47, "missing calls")
    DEST.mkdir(exist_ok=True)
    archive(
        "Owner-Audio.zip",
        {f"Owner/audio/{r['code']}.wav": OUT / r["code"] / "candidate.wav" for r in rr},
    )
    split(DEST)
    if audio_only:
        return
    html = report(rr)
    files = {
        "Report.html": html,
        "owner_qc.py": (HERE / "owner_qc.py").read_bytes(),
        "WINDOWS.md": (HERE / "WINDOWS.md").read_bytes(),
        "dependencies.json": (HOME / "dependencies/graph.json").read_bytes(),
    }
    for r in rr:
        code = r["code"]
        for name, folder in (("record", "records"), ("candidate", "masked_text")):
            files[f"{folder}/{code}.json"] = (
                OUT / code / (name + ".json")
            ).read_bytes()
    for part in ("summary", "inputs"):
        for p in (OUT / part).iterdir():
            if p.is_file():
                files[part + "/" + p.name] = p.read_bytes()
    for name in ("audition.json", "followup.json", "masked_checks.json"):
        files["replay/" + name] = (HOME / name).read_bytes()
    checks = {k: digest(v) for k, v in files.items()}
    files["manifest.json"] = enc(
        {
            "format": "owner-1",
            "lock": LOCK,
            "release": digest(enc(checks)),
            "files": checks,
        }
    )
    kit = {"Owner/" + k: v for k, v in files.items()}
    kit["OwnerQC.bat"] = (
        (HERE / "OwnerQC.bat")
        .read_text(encoding="utf-8")
        .replace("\n", "\r\n")
        .encode()
    )
    archive("Owner-Review.zip", kit)
    emit(DEST / "Report.html", html)
    require((DEST / "Owner-Review.zip").stat().st_size <= 30 * 2**20, "size")
    checks = {
        p.name: sha(p) for p in sorted(DEST.iterdir()) if p.suffix in (".html", ".zip")
    }
    emit(
        DEST / "SHA256SUMS.txt",
        "".join(f"{h}  {n}\n" for n, h in checks.items()).encode(),
    )
    print(checks["Owner-Review.zip"], "Owner-Review.zip")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-only", action="store_true")
    main(parser.parse_args().audio_only)
