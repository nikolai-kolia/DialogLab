"""Фрагменты повторной проверки T01. Только в закрытой среде, без внешнего ASR."""

import hashlib
import io
import subprocess
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
AREA = ROOT / "private/S2-pilot-ready"
INP = ROOT / "private/S2-audio-full/input/T01"
MASTER = "9dff4abe670a23a4d121eb430b8fca6c8a53976d0b96d41142140ffc8184d4e6"
SPECS = {
    "return": ("source", 41000, 43950, ""),
    "context": ("source", 32000, 46530, ""),
    "slow": ("source", 40000, 46530, "atempo=0.70"),
    "quiet": (
        "source",
        41000,
        43950,
        "highpass=f=170,lowpass=f=4400,acompressor=threshold=0.02:ratio=5:attack=4:release=50:makeup=3,alimiter=limit=0.9:latency=1,atempo=0.8",
    ),
    "left": ("L", 40500, 46530, "atempo=0.8"),
    "right": ("R", 40500, 46530, "atempo=0.8"),
    "prior": ("A", 32000, 46530, ""),
    "candidate": ("B", 32000, 46530, ""),
    "whole": ("B", 0, 46530, ""),
    "side": (
        "difference",
        41000,
        44900,
        "volume=3,alimiter=limit=0.85:latency=1,atempo=0.72",
    ),
    "first": ("source", 41200, 42000, ""),
    "second": ("source", 42390, 43950, ""),
    "left_edge": ("source", 32900, 35050, "atempo=0.75"),
    "seam": ("B", 40600, 44900, "atempo=0.65"),
}


def require(ok, what):
    if not ok:
        raise ValueError(what)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pcm(raw):
    with wave.open(io.BytesIO(raw)) as w:
        require(
            w.getparams()[:3] == (1, 2, 16000) and w.getcomptype() == "NONE",
            "Формат WAV",
        )
        samples = w.readframes(w.getnframes())
        require(len(samples) == w.getnframes() * 2, "Неполный PCM")
        return samples


def wav(x):
    require(len(x) % 2 == 0, "Неполный отсчёт")
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(x)
    return b.getvalue()


def decode(path, first, last, ch=None):
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-i",
        str(path),
        "-af",
        f"atrim=start_sample={first}:end_sample={last},"
        + (f"pan=mono|c0=c{ch}," if ch is not None else "")
        + "aresample=16000",
        "-ac",
        "1",
        "-f",
        "s16le",
        "-",
    ]
    return subprocess.check_output(cmd)


def mask(x, start, end):
    require(0 <= start < end <= len(x) // 32, "Границы")
    return x[: start * 32] + bytes((end - start) * 32) + x[end * 32 :]


def excerpt(tag):
    src, start, end, fx = SPECS[tag]
    normalized = pcm((INP / "0.wav").read_bytes())
    require(sha(normalized) == MASTER, "Шкала изменилась")
    if src in ("L", "R", "difference"):
        import json

        meta = json.loads((INP / "record.json").read_bytes())
        flac = ROOT / meta["paths"][0]
        require(
            sha(flac.read_bytes()) == meta["sha"][0]
            and meta["frames"] == [[0, 2051973]],
            "Источник",
        )
        if src == "difference":
            import numpy as np

            l, r = [
                np.frombuffer(decode(flac, 0, 2051973, i), "<i2").astype("int32")
                for i in (0, 1)
            ]
            x = ((l - r) // 2).astype("<i2").tobytes()
        else:
            x = decode(flac, 0, 2051973, "LR".index(src))
    elif src in ("A", "B"):
        x = mask(normalized, 35050, 43950 if src == "A" else 41000)
    else:
        x = normalized
    require(len(x) == 46530 * 32, "Длина")
    raw = x[start * 32 : end * 32]
    out = raw
    if fx:
        out = subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "s16le",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-i",
                "-",
                "-af",
                fx,
                "-f",
                "s16le",
                "-",
            ],
            input=raw,
        )
    blob = wav(out)
    return blob, dict(
        code="T01",
        tag=tag,
        stream=src,
        source_pcm=sha(x),
        span_ms=[start, end],
        input_sha256=sha(raw),
        filter=fx,
        output_samples=len(out) // 2,
        wav_sha256=sha(blob),
    )
