"""Локальные измерения смешанного звука. Метки кластеров имеют смысл только внутри интервала."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
import numpy as np
import sherpa_onnx
from intake import ROOT, load_batch, require, sha

sys.path.insert(0, str(ROOT / "research/data"))
from inspect_infobay import make_recognizer

FS = 16000
RESOURCES = ROOT / "data/interim/shevelev/resources"
ASR_HASH = {
    "tokens.txt": "93bbbc0bae6b78c0bbb743d4aa9fded3bb5ff3aac5f0200e3a769a5a05e0fdf6",
    "encoder.int8.onnx": "e0db705e94ec35d803b1df4f40cda23d064e1142977c80ab288430b109777a9d",
    "decoder.onnx": "89b3088a9e20e1ef7f2e85ce1a3478afe6a9c4ac57369cabcc4beb8e95328ea0",
    "joiner.int8.onnx": "b55784b071ab7512eab4c7c44e4f5478284ef33c83562cc6a249b972515a31e5",
}
DIAR_HASH = {
    "reverb-v1.onnx": "8249e2e323f8fb0566a387d94b40a73d0b75d54ee60d02dcd729a56a5ba8ecea",
    "wespeaker_en_voxceleb_resnet34.onnx": "5ef208a9da1453335308a6b6f4e6dfbd7e183a38b604de0a57664f45d257fe94",
}


def analysis_dir(batch):
    return ROOT / "data/interim/shevelev" / batch.name / "analysis"


def diarizer(num_clusters=-1, shift_ratio=0.1):
    cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(RESOURCES / "reverb-v1.onnx"), window_shift_ratio=shift_ratio
            )
        ),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(RESOURCES / "wespeaker_en_voxceleb_resnet34.onnx"), num_threads=1
        ),
        clustering=sherpa_onnx.FastClusteringConfig(
            num_clusters=num_clusters, threshold=0.5
        ),
        min_duration_on=0.3,
        min_duration_off=0.5,
    )
    require(cfg.validate(), "Настройки диаризации")
    return sherpa_onnx.OfflineSpeakerDiarization(cfg)


def decode_interval(path, seg):
    start, end = int(seg["clip_start_frame"]), int(seg["clip_end_frame_exclusive"])
    flt = f"atrim=start_sample={start}:end_sample={end},aresample=16000:resampler=swr"
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-f",
            "flac",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-af",
            flt,
            "-c:a",
            "pcm_f32le",
            "-f",
            "f32le",
            "pipe:1",
        ]
    )
    tracks = np.frombuffer(data, dtype="<f4").reshape(-1, 2)
    require(
        abs(len(tracks) - (end - start) * FS / 44100) <= 2,
        "Неверная частота или длительность декодирования",
    )
    return tracks


def vad_ranges(signal):
    frames = signal[: len(signal) // 320 * 320].reshape(-1, 320)
    active = np.sqrt(np.mean(frames**2, axis=1)) > 0.005
    borders = np.flatnonzero(np.diff(np.r_[False, active, False].astype("int8")))
    return [[int(a) * 0.02, int(b) * 0.02] for a, b in borders.reshape(-1, 2)]


def recognize(signal, recognizer):
    rows = []
    for i in range(0, len(signal), 12 * FS):
        samples = signal[i : i + 12 * FS]
        stream = recognizer.create_stream()
        stream.accept_waveform(FS, np.r_[samples, np.zeros(FS, dtype=np.float32)])
        stream.input_finished()
        while recognizer.is_ready(stream):
            recognizer.decode_stream(stream)
        rows.append(
            {
                "start_s": i / FS,
                "end_s": (i + len(samples)) / FS,
                "text": recognizer.get_result(stream).strip(),
            }
        )
    return rows


def measure_segment(signal, scope, diar):
    if scope == "excerpt_speed":
        return {
            "timing_policy": "excluded_speed",
            "vad_s": None,
            "anonymous_clusters": None,
        }
    intervals = [
        {
            "start_s": max(0, r.start),
            "end_s": min(len(signal) / FS, r.end),
            "cluster": r.speaker,
        }
        for r in diar.process(signal).sort_by_start_time()
    ]
    return {
        "timing_policy": "segment_only",
        "vad_s": vad_ranges(signal),
        "anonymous_clusters": intervals,
    }


def analyze(batch, model, select=None, compare=False, resume=False):
    receipt, rows, edits = load_batch(batch)
    for directory, hashes in [(model, ASR_HASH), (RESOURCES, DIAR_HASH)]:
        for name, h in hashes.items():
            require(sha(directory / name) == h, "Checksum " + name)
    asr = make_recognizer(model)
    shift_ratio = 0.5 if compare else 0.1
    diar = diarizer(shift_ratio=shift_ratio)
    two = diarizer(2, shift_ratio) if compare else None
    out = analysis_dir(batch)
    out.mkdir(parents=True, exist_ok=True)
    basefile = ROOT / "research/features/feature_dictionary.csv"
    with basefile.open(encoding="utf-8") as f:
        keys = [r["feature_id"] for r in csv.DictReader(f) if r["status"] == "computed"]
    versions = {
        "sherpa_onnx": sherpa_onnx.__version__,
        "numpy": np.__version__,
        "python": sys.version.split()[0],
        "ffmpeg": subprocess.check_output(
            ["ffmpeg", "-version"], text=True
        ).splitlines()[0],
        "adapter_sha256": sha(Path(__file__)),
        "window_shift_ratio": shift_ratio,
        "clustering_modes": [-1, 2] if compare else [-1],
        "asr_adapter_sha256": sha(ROOT / "research/data/inspect_infobay.py"),
        "asr_model": ASR_HASH,
        "diar_models": DIAR_HASH,
        "base_dictionary_sha256": sha(basefile),
    }
    call_ids = select or receipt["checked_ids"]
    require(set(call_ids) <= set(receipt["checked_ids"]), "Файл отсутствует в поставке")
    receipt_hash = sha(batch / "receipt.json")
    for cid in call_ids:
        row = rows[cid]
        path = batch / row["path"]
        require(sha(path) == row["sha256"], "Изменён исходный FLAC")
        target = out / (cid + ".json")
        if resume and target.is_file():
            previous = json.loads(target.read_bytes())
            if (
                previous["call_id"] == cid
                and previous["source_sha256"] == row["sha256"]
                and previous["input_receipt"] == receipt_hash
                and previous["versions"] == versions
            ):
                continue
        parts = []
        for seg in edits[cid]:
            tracks = decode_interval(path, seg)
            signal = np.mean(tracks, axis=1)
            windows = recognize(signal, asr)
            corr = (
                float(np.corrcoef(tracks.T)[0, 1])
                if np.all(np.std(tracks, axis=0) > 0)
                else None
            )
            part = {
                "segment": int(seg["segment"]),
                "clip_offset_frame": int(seg["clip_start_frame"]),
                "source_start_s": float(seg["source_start_s"]),
                "stereo_correlation": corr,
                "asr_windows": windows,
                **measure_segment(signal, row["scope"], diar),
            }
            if compare:
                part["two_clusters"] = measure_segment(signal, row["scope"], two)[
                    "anonymous_clusters"
                ]
            parts.append(part)
        base = dict.fromkeys(keys)
        base["duration_s"] = row["duration_s"]
        payload = {
            "call_id": cid,
            "case_group": row["case_group"],
            "source_sha256": row["sha256"],
            "input_receipt": receipt_hash,
            "versions": versions,
            "channel_layout": "published_stereo_mix",
            "speaker_roles": None,
            "no_cross_segment_timing": True,
            "parts": parts,
            "baseline30": base,
            "mixed_text_tokens": sum(
                len(re.findall(r"[а-яё]+", w["text"].lower()))
                for p in parts
                for w in p["asr_windows"]
            ),
        }
        with NamedTemporaryFile("w", encoding="utf-8", dir=out, delete=False) as f:
            json.dump(payload, f, ensure_ascii=False, allow_nan=False)
            f.write("\n")
        Path(f.name).replace(target)
        print(cid, row["duration_s"], len(parts), "segments", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch", type=Path, required=True)
    p.add_argument("--asr-model", type=Path, required=True)
    p.add_argument("--only", nargs="+")
    p.add_argument(
        "--compare-clusters",
        action="store_true",
        help="На тех же интервалах повторить диаризацию с K=2",
    )
    p.add_argument(
        "--resume",
        action="store_true",
        help="Пропустить файлы с совпадающими входами и версией",
    )
    p.add_argument("--workers", type=int, default=1)
    a = p.parse_args()
    if not 1 <= a.workers <= 4:
        p.error("Допустимо 1–4 процесса")
    if a.workers == 1:
        analyze(a.batch, a.asr_model, a.only, a.compare_clusters, a.resume)
    else:
        receipt, rows, _ = load_batch(a.batch)
        ids = a.only or receipt["checked_ids"]
        require(
            set(ids) <= set(receipt["checked_ids"]) and len(ids) == len(set(ids)),
            "Неверный список файлов",
        )
        groups = [[] for _ in range(a.workers)]
        loads = [0.0] * a.workers
        for cid in sorted(ids, key=lambda i: rows[i]["duration_s"], reverse=True):
            i = loads.index(min(loads))
            groups[i].append(cid)
            loads[i] += rows[cid]["duration_s"]
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            jobs = [
                pool.submit(
                    analyze, a.batch, a.asr_model, g, a.compare_clusters, a.resume
                )
                for g in groups
                if g
            ]
            for job in jobs:
                job.result()
