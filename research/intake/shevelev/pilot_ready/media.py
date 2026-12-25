"""Компактная доставка уже проверенных копий. FLAC только транспорт, проверяем заголовок WAV и отсчёты."""

import base64
import os
import subprocess
import tempfile
from pathlib import Path
from .clips import AREA, pcm, require, sha, wav
from .sources import from_owner, keep, read, sources
from .review import selection


def flac(raw):
    x = pcm(raw)
    require(wav(x) == raw, "Ожидался канонический PCM WAV")
    with tempfile.TemporaryDirectory(dir=AREA / "work") as d:
        path = Path(d) / "mono.flac"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-i",
                "pipe:0",
                "-map_metadata",
                "-1",
                "-c:a",
                "flac",
                "-compression_level",
                "8",
                str(path),
            ],
            input=raw,
            check=True,
        )
        return path.read_bytes()


def transport(key, raw):
    f = AREA / "work/transport" / (key + ".flac")
    if not f.exists():
        keep(f, flac(raw))
    out = f.read_bytes()
    decoded = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", "pipe:0", "-f", "s16le", "-"],
        input=out,
    )
    require(
        out[:4] == b"fLaC" and wav(decoded) == raw and pcm(raw) == decoded,
        "Повреждён транспорт " + key,
    )
    return dict(
        wav=sha(raw), pcm=sha(decoded), flac=sha(out), frames=len(decoded) // 2
    ), base64.b64encode(out).decode()


def transports(data):
    _, large = selection(data)
    raw = (AREA / "work/case/T01-B.wav").read_bytes()
    require(
        sha(raw) == read(AREA / "work/case/MASKS.json")["records"]["T01"]["wav_sha256"],
        "Манифест Б",
    )
    bundle = {"T01-B": transport("T01-B", raw)}
    for c in large:
        bundle[c] = transport(c, from_owner(data["rows"][c]))
    return bundle


if __name__ == "__main__":
    os.umask(0o077)
    data = sources()
    small, _ = selection(data)
    bundle = transports(data)
    for use in (True, False):
        items = [
            b for k, (_, b) in bundle.items() if ((k in small or k == "T01-B") == use)
        ]
        print(len(items), sum(map(len, items)), "base64 bytes")
