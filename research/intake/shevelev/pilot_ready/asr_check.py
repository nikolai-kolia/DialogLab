"""Закрытое дополнительное распознавание T01 на имеющихся локальных весах."""

import argparse
import json
import os
from pathlib import Path
from .clips import AREA, excerpt, pcm, sha, require

FILES = ["tokens.txt", "encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx"]


def run(model):
    import sherpa_onnx as sh
    import numpy as np

    recog = sh.OnlineRecognizer.from_transducer(
        tokens=str(model / FILES[0]),
        encoder=str(model / FILES[1]),
        decoder=str(model / FILES[2]),
        joiner=str(model / FILES[3]),
        num_threads=2,
    )
    trials = {}
    for tag in (
        "return",
        "left",
        "right",
        "candidate",
        "slow",
        "quiet",
        "context",
        "whole",
    ):
        b, receipt = excerpt(tag)
        stream = recog.create_stream()
        x = np.frombuffer(pcm(b), dtype="<i2").astype("float32") / 32768
        stream.accept_waveform(16000, np.concatenate([x, np.zeros(16000, np.float32)]))
        stream.input_finished()
        while recog.is_ready(stream):
            recog.decode_stream(stream)
        trials[tag] = {
            "wav_sha256": receipt["wav_sha256"],
            "text": recog.get_result(stream),
        }
    return {
        "tool": "sherpa-onnx",
        "version": sh.__version__,
        "model": model.name,
        "model_hashes": {f: sha((model / f).read_bytes()) for f in FILES},
        "padding_ms": 1000,
        "purpose": "diagnostic_only",
        "trials": trials,
    }


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    opt = parser.parse_args()
    path = AREA / "local" / "asr.json"
    d = run(opt.model)
    if path.exists():
        require(json.loads(path.read_bytes()) == d, "Результат ASR изменился")
    else:
        with path.open("x", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2, sort_keys=True)
    print("Проверено коротких и контрольных входов", len(d["trials"]))
