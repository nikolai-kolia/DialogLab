"""Скрининг повторов издания. Только проверка тождества записи, без распознавания лиц."""

from collections import defaultdict
from itertools import combinations

import numpy as np

from .core import visible_voice

FRAME = 1600  # 100 ms
WIDTH = 40  # 4 s
HOP = 20  # запрос раз в две секунды
THRESHOLD = 0.88
MIN_MATCH = 0.90
WORDS = 8


def pcm_windows(raw, parts):
    """Индексируем 100-мс блоки в пределах каждой части, пропускаем очень тихие окна."""
    pcm = np.frombuffer(raw, dtype="<i2")
    for i, (a, b) in enumerate(parts, 1):
        x = pcm[16 * a : 16 * b]
        n = len(x) // FRAME
        if n < WIDTH:
            continue
        block = x[: n * FRAME].reshape(n, FRAME).astype(float)
        vol = np.mean(block**2, axis=1)
        band = abs(np.fft.rfft(block * np.hanning(FRAME))) ** 2
        # Устойчивость к постоянному усилению и различиям в спектре каналов.
        logs = np.log1p(
            np.stack(
                [
                    np.mean(band[:, a:b], axis=1)
                    for a, b in [(10, 40), (40, 90), (90, 180), (180, 360)]
                ],
                axis=1,
            )
        )
        w = np.lib.stride_tricks.sliding_window_view(logs, WIDTH, axis=0)
        v = np.lib.stride_tricks.sliding_window_view(vol, WIDTH)
        sel = np.flatnonzero(
            np.count_nonzero(v > (32768 * 10 ** (-48 / 20)) ** 2, axis=1) >= 12
        )
        if not len(sel):
            continue
        data = w[sel].copy()
        data -= data.mean(axis=-1, keepdims=True)
        mat = data.reshape(len(sel), -1)
        mat /= np.maximum(np.linalg.norm(mat, axis=1, keepdims=True), 1e-10)
        yield i, a, sel, mat.astype("f"), x


def align(x, y):
    """Коэффициент корреляции для одного и того же фрагмента с лагом ±100 мс."""
    a = x.astype(float)
    b = y.astype(float)
    a = a - a.mean()
    b = b - b.mean()
    norm = np.linalg.norm(a) * np.linalg.norm(b)
    if norm == 0:
        return 0.0
    n = 1 << int(len(a) + len(b) - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)
    return float(
        max(np.max(np.abs(corr[: FRAME + 1])), np.max(np.abs(corr[-FRAME:]))) / norm
    )


def screening(records):
    packs = []
    for code, (raw, parts) in sorted(records.items()):
        for bundle in pcm_windows(raw, parts):
            packs.append((code, *bundle))
    count = queries = candidates = 0
    flagged = {}
    pairs = set()
    for j, (code, part, offset, ids, features, pcm) in enumerate(packs):
        q = np.flatnonzero(ids % HOP == 0)
        if not len(q):
            continue
        queries += len(q)
        for t, (other, part2, offset2, ids2, features2, pcm2) in enumerate(packs):
            if j == t:
                continue
            if code != other:
                pairs.add(tuple(sorted((code, other))))
            # Сверяем в обоих направлениях. Совпадающие узлы сетки учитываем лишь однажды.
            select = slice(None) if j < t else ids2 % HOP != 0
            subset = ids2[select]
            count += len(q) * len(subset)
            similarities = features[q] @ features2[select].T
            for i, k in zip(*np.where(similarities >= THRESHOLD), strict=True):
                candidates += 1
                a, b = int(ids[q[i]]), int(subset[k])
                rho = align(
                    pcm[a * FRAME : (a + WIDTH) * FRAME],
                    pcm2[b * FRAME : (b + WIDTH) * FRAME],
                )
                if rho < MIN_MATCH:
                    continue
                links = sorted(
                    [(code, part, offset + a * 100), (other, part2, offset2 + b * 100)]
                )
                key = tuple(link[0] for link in links)
                if key not in flagged or rho > flagged[key]["correlation"]:
                    flagged[key] = {
                        "codes": list(key),
                        "part": [v[1] for v in links],
                        "start_ms": [v[2] for v in links],
                        "correlation": round(rho, 5),
                    }
    return {
        "queries": queries,
        "parts_indexed": len(packs),
        "inter_record_pairs": len(pairs),
        "comparisons": count,
        "spectral_candidates": candidates,
        "matched_pairs": [flagged[k] for k in sorted(flagged)],
    }


def repeated_text(records):
    """Не сохранять строки, адреса и даже хеши фраз. Границы частей сохраняются."""
    locations = defaultdict(list)
    for code, turns in records.items():
        parts = defaultdict(list)
        for t in sorted(turns, key=lambda t: (t["part"], t["start"], t["n"])):
            if visible_voice(t):
                parts[t["part"]].extend(
                    (str(token), t["start"], t["end"]) for token in t["norm"] if token
                )
        for part, tokens in parts.items():
            for i in range(len(tokens) - WORDS + 1):
                w = tokens[i : i + WORDS]
                locations[tuple(t[0] for t in w)].append(
                    (code, part, min(t[1] for t in w), max(t[2] for t in w))
                )
    pairs = {}
    for occur in locations.values():
        for a, b in combinations(sorted(occur), 2):
            if a[0] == b[0]:
                continue
            key = (a[0], b[0])
            item = pairs.setdefault(
                key,
                {
                    "codes": list(key),
                    "part": [a[1], b[1]],
                    "example_ms": [list(a[2:]), list(b[2:])],
                    "shared_windows": 0,
                },
            )
            item["shared_windows"] += 1
    return [pairs[k] for k in sorted(pairs)]


def control(raw):
    # Две копии одного реального окна. Никакой синтезированной речи.
    ms = len(raw) // 32
    if ms < 21000:
        raise ValueError("Недостаточно данных для положительной пробы")
    snip = raw[32 * 43 : 32 * 20043]
    return screening(
        {"first": (raw[: 32 * 20000], [[0, 20000]]), "shift": (snip, [[0, 20000]])}
    )
