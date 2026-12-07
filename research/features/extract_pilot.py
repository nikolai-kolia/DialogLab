"""Извлечение признаков завершённых диалогов InfoBay. Запуск из любого каталога."""

import argparse
import csv
import hashlib
import io
import json
import platform
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

import numpy as np
import spacy
import srsly
from spacy.strings import hash_string

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "data"))
from inspect_infobay import MANIFEST, ROOT, load_channel

ROLE_FILE = HERE / "pilot_roles.json"
DICTIONARY = HERE / "feature_dictionary.csv"
RESOURCE = (
    ROOT / "data/interim/S2-prep/resources/ru_core_news_md-3.8.0-py3-none-any.whl"
)
MODEL_URL = (
    "https://github.com/explosion/spacy-models/releases/download/ru_core_news_md-3.8.0/"
    + RESOURCE.name
)
MODEL_SHA = "43f456d40e4b70726874e01ce01fce32f50089ba98a2660292e9a6c63a06ebe9"
FRAME = 320  # 20 мс PCM16, 16 кГц
FS = 16000
TOKEN = re.compile(r"[а-яё]+", re.IGNORECASE)
FILLERS = {"ну", "ээ", "эм", "значит"}
QUESTIONS = {
    "как",
    "какой",
    "какая",
    "какие",
    "какое",
    "сколько",
    "почему",
    "зачем",
    "где",
    "когда",
}
STOP = set(
    "это как для что вот так вам нас вас уже тут мне или ещё еще она они кто там был была были есть тоже если нет да мы вы его эту при под про над без где тут так вот наш ваш мои все всё раз".split()
)


def digest(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def semantic_resource(download):
    if not RESOURCE.exists():
        if not download:
            raise ValueError(
                "Нет словарных векторов. При первом запуске добавьте --fetch-vectors."
            )
        RESOURCE.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=RESOURCE.parent, delete=False) as tmp:
            path = Path(tmp.name)
        try:
            with urlopen(MODEL_URL, timeout=90) as src, path.open("wb") as out:
                import shutil

                shutil.copyfileobj(src, out)
            if digest(path) != MODEL_SHA:
                raise ValueError("SHA-256 загруженной модели не совпал")
            path.replace(RESOURCE)
        finally:
            path.unlink(missing_ok=True)
    if digest(RESOURCE) != MODEL_SHA:
        raise ValueError("Проверка SHA-256 векторной модели не прошла")
    # Читаем только таблицу и индекс. Код из wheel не импортируется.
    prefix = "ru_core_news_md/ru_core_news_md-3.8.0/vocab/"
    with zipfile.ZipFile(RESOURCE) as z:
        index = srsly.msgpack_loads(z.read(prefix + "key2row"))
        matrix = np.load(io.BytesIO(z.read(prefix + "vectors")), allow_pickle=False)
    return index, matrix


def ratio(n, d):
    return float(n / d) if d else None


def centroid(tokens, resource):
    index, vectors = resource
    eligible = [t for t in tokens if len(t) >= 3 and t not in STOP]
    counts = Counter(
        row for t in eligible if (row := index.get(hash_string(t))) is not None
    )
    known = sum(counts.values())
    # Счётчик сохраняет вес повторных употреблений, в том числе у общих строк векторов.
    if not counts:
        return None, ratio(0, len(eligible)), 0
    v = np.average(vectors[list(counts)], weights=list(counts.values()), axis=0)
    return v, ratio(known, len(eligible)), known


def cosine(a, b):
    if a is None or b is None:
        return None
    norm = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.clip(np.dot(a, b) / norm, -1, 1)) if norm else None


def pitch(signal):
    # Короткие кадры с шагом 100 мс. Нормированная автокорреляция по общей части пары.
    size = 640
    if len(signal) < size:
        return None, 0
    frames = np.lib.stride_tricks.sliding_window_view(signal, size)[::1600]
    frequencies = []
    lags = np.arange(46, 214)
    for start in range(0, len(frames), 256):
        x = frames[start : start + 256].astype(np.float64)
        x -= x.mean(axis=1, keepdims=True)
        x = x[np.mean(x * x, axis=1) > 0.005**2]
        if not len(x):
            continue
        spec = np.fft.rfft(x, n=2048, axis=1)
        acf = np.fft.irfft(np.abs(spec) ** 2, n=2048, axis=1)[:, lags]
        energy = np.pad(np.cumsum(x * x, axis=1), ((0, 0), (1, 0)))
        denom = np.sqrt(energy[:, size - lags] * (energy[:, -1:] - energy[:, lags]))
        cor = np.divide(acf, denom, out=np.zeros_like(acf), where=denom > 1e-12)
        peaks = (cor[:, 1:-1] >= cor[:, :-2]) & (cor[:, 1:-1] > cor[:, 2:])
        middle = cor[:, 1:-1]
        best = np.where(peaks, middle, -1).max(axis=1, keepdims=True)
        keep = peaks & (middle >= np.maximum(0.65, 0.9 * best))
        chosen = keep.any(axis=1)
        frequencies.extend(FS / lags[1:-1][np.argmax(keep[chosen], axis=1)])
    return (float(np.median(frequencies)) if len(frequencies) >= 10 else None), len(
        frequencies
    )


def audio_stats(signal):
    frames = signal[: len(signal) // FRAME * FRAME].reshape(-1, FRAME)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    active = rms > 0.005
    levels = 20 * np.log10(rms[active])
    energy_iqr = None
    if len(levels) >= 2:
        q25, q75 = np.percentile(levels, [25, 75])
        energy_iqr = float(q75 - q25)
    f0, n_pitch = pitch(signal)
    return active, {
        "rms_dbfs": float(np.median(levels)) if len(levels) else None,
        "rms_iqr_db": energy_iqr,
        "f0_hz": f0,
        "f0_frames": n_pitch,
        "active_fraction": float(active.mean()),
    }


def switches(a, b):
    # Сохраняем устойчивые интервалы эксклюзивной активности >=200 мс.
    state = a.astype("int8") - b.astype("int8")
    edges = np.r_[0, np.flatnonzero(np.diff(state)) + 1, len(state)]
    stable = state[edges[:-1]][(np.diff(edges) >= 10) & (state[edges[:-1]] != 0)]
    return int(np.count_nonzero(np.diff(stable)))


def extract(call, seller, resource):
    source = ROOT / call["asr_path"]
    if digest(source) != call["asr_sha256"]:
        raise ValueError(f"SHA-256 ASR {call['id']} не совпал")
    text = json.loads(source.read_text(encoding="utf-8"))
    if text["conversation_id"] != call["id"] or text["text_origin"] != "asr_unverified":
        raise ValueError("ASR относится к другой записи или версии")
    duration = call["duration_s"]
    if [a["channel"] for a in call["audio"]] != [
        "SPEAKER_00",
        "SPEAKER_01",
    ] or type(seller) is not int or seller not in (0, 1):
        raise ValueError("Нарушена схема каналов")
    tokens = [[], []]
    aligned = {}
    for window in text["windows"]:
        if type(window["channel"]) is not int or window["channel"] not in (0, 1) or not (
            0 <= window["start_s"] < window["end_s"] <= duration
        ):
            raise ValueError("Канал или время ASR за границами записи")
        channel = window["channel"]
        words = TOKEN.findall(window["text"].lower())
        tokens[channel].extend(words)
        grouping = aligned.setdefault((window["start_s"], window["end_s"]), {})
        if channel in grouping:
            raise ValueError("Повтор окна ASR внутри канала")
        grouping[channel] = words
    if not all(tokens):
        raise ValueError("Нет распознанных слов для одной или обеих сторон. Требуется проверка ASR")
    result = {"duration_s": duration}
    active, semantics = {}, {}
    for name, ch in [("seller", seller), ("client", 1 - seller)]:
        signal = load_channel(call["audio"][ch])
        if len(signal) != round(duration * FS):
            raise ValueError("Длительность дорожки расходится с манифестом")
        active[name], stats = audio_stats(signal)
        words = tokens[ch]
        semantics[name], coverage, _ = centroid(words, resource)
        n = len(words)
        stats.update(
            tokens=n,
            ttr=ratio(len(set(words)), n),
            filler_per100=ratio(100 * sum(t in FILLERS for t in words), n),
            question_per100=ratio(100 * sum(t in QUESTIONS for t in words), n),
            words_per_active_min=ratio(60 * n, active[name].sum() * FRAME / FS),
            vector_coverage=coverage,
        )
        result.update({name + "_" + k: v for k, v in stats.items()})
    local_similarities = []
    for group in aligned.values():
        if len(group) == 2:
            left, _, n_left = centroid(group[0], resource)
            right, _, n_right = centroid(group[1], resource)
            if min(n_left, n_right) >= 3:
                similarity = cosine(left, right)
                if similarity is not None:
                    local_similarities.append(similarity)
    a, b = active["seller"], active["client"]
    result.update(
        local_topic_cosine=(
            float(np.median(local_similarities)) if local_similarities else None
        ),
        local_topic_pairs=len(local_similarities),
        topic_cosine=cosine(semantics["seller"], semantics["client"]),
        overlap_fraction=float((a & b).mean()),
        silence_fraction=float((~a & ~b).mean()),
        seller_activity_share=ratio(a.sum(), a.sum() + b.sum()),
        switches_per_min=60 * switches(a, b) / duration,
    )
    return {k: round(v, 6) if isinstance(v, float) else v for k, v in result.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch-vectors",
        action="store_true",
        help="Получить открытую модель при её отсутствии",
    )
    parser.add_argument(
        "--only",
        choices=["IB01", "IB02", "IB03", "IB04", "IB05"],
        help="Технический прогон одной записи",
    )
    args = parser.parse_args()
    resource = semantic_resource(args.fetch_vectors)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    roles = json.loads(ROLE_FILE.read_text(encoding="utf-8"))["calls"]
    with DICTIONARY.open(encoding="utf-8", newline="") as f:
        required = {
            r["feature_id"] for r in csv.DictReader(f) if r["status"] == "computed"
        }
    rows = []
    for call in manifest["pilot"]["conversations"]:
        if args.only and args.only != call["id"]:
            continue
        values = extract(call, roles[call["id"]]["seller"], resource)
        if set(values) != required:
            raise ValueError(f"Расхождение со словарём: {set(values)^required}")
        rows.append(dict(conversation_id=call["id"], values=values))
    payload = {
        "pipeline": "S2-prep-v1",
        "scope": "completed_dialogue",
        "data_version": manifest["version"],
        "sha256": {
            p.name: digest(p)
            for p in (
                MANIFEST,
                ROLE_FILE,
                DICTIONARY,
                Path(__file__),
                RESOURCE,
                HERE.parent / "data/inspect_infobay.py",
            )
        },
        "versions": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "spacy": spacy.__version__,
            "srsly": srsly.__version__,
        },
        "rows": rows,
    }
    out = ROOT / "data/processed/S2-prep" / ((args.only or "pilot") + ".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=out.parent, delete=False
    ) as tmp:
        tmp.write(content)
    Path(tmp.name).replace(out)
    print(
        f"{out.relative_to(ROOT)}: {len(rows)} × {len(required)}, SHA-256 {digest(out)}"
    )


if __name__ == "__main__":
    main()
