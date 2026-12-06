"""Воспроизвести аудит публичного некоммерческого образца InfoBay из корня проекта."""

import argparse
import hashlib
import json
import shutil
import wave
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).with_name("data_manifest.json")


def fetch_verified(entry):
    path = ROOT / entry["path"]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_file = NamedTemporaryFile(dir=path.parent, delete=False)
        tmp = Path(temp_file.name)
        try:
            with temp_file, urlopen(entry["url"], timeout=45) as source:
                shutil.copyfileobj(source, temp_file)
            with tmp.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != entry["sha256"]:
                    raise ValueError(f"Контрольная сумма не совпала: {path.name}")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError(f"Требуется проверить локальный файл {path}")
    return path


def load_channel(entry):
    with wave.open(str(fetch_verified(entry))) as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError("Ожидался моно PCM16, 16 кГц")
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype("float32") / 32768


def make_recognizer(model):
    import sherpa_onnx
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(model / "tokens.txt"), encoder=str(model / "encoder.int8.onnx"),
        decoder=str(model / "decoder.onnx"), joiner=str(model / "joiner.int8.onnx"),
        num_threads=2, decoding_method="greedy_search", provider="cpu",
    )


def transcribe(signal, channel, recognizer):
    rows = []
    for start in range(0, len(signal), 30 * 16000):
        samples = signal[start:start + 30 * 16000]
        stream = recognizer.create_stream()
        stream.accept_waveform(16000, np.concatenate([samples, np.zeros(16000, dtype="float32")]))
        stream.input_finished()
        while recognizer.is_ready(stream):
            recognizer.decode_stream(stream)
        text = recognizer.get_result(stream).strip()
        if text:
            rows.append(dict(channel=channel, start_s=start / 16000,
                             end_s=(start + len(samples)) / 16000, text=text))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, help="Каталог модели sherpa-onnx для локальной черновой ASR")
    args = parser.parse_args()
    recognizer = make_recognizer(args.model) if args.model else None
    manifest = json.loads(MANIFEST.read_text())
    for call in manifest["pilot"]["conversations"]:
        tracks = [load_channel(item) for item in call["audio"]]
        if len(tracks) != 2 or len(tracks[0]) != len(tracks[1]):
            raise ValueError(f"Непарные каналы {call['id']}")
        activity = []
        rows = []
        for idx, signal in enumerate(tracks):
            frames = signal[:len(signal) // 320 * 320].reshape(-1, 320)
            activity.append(np.sqrt(np.mean(frames ** 2, axis=1)) > 0.005)
            if recognizer:
                rows.extend(transcribe(signal, idx, recognizer))
        if recognizer:
            path = ROOT / call["asr_path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            rows.sort(key=lambda row: (row["start_s"], row["channel"]))
            payload = dict(conversation_id=call["id"], text_origin="asr_unverified", windows=rows)
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
                json.dump(payload, tmp, ensure_ascii=False, indent=2)
                tmp.write("\n")
            Path(tmp.name).replace(path)
        print(call["id"], f"{len(tracks[0]) / 16000:.3f} с",
              f"активных окон сразу в двух каналах: {np.count_nonzero(activity[0] & activity[1])}",
              f"всего окон: {len(activity[0])}")


if __name__ == "__main__":
    main()
