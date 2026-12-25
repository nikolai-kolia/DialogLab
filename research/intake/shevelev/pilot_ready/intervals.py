"""Интервалы в миллисекундах, без сжатия времени. Конец не включён."""

from itertools import combinations
from .clips import require


def union(spans):
    result = []
    for a, b in sorted(spans):
        require(
            type(a) is int and type(b) is int and 0 <= a < b,
            "Пустой или некорректный интервал",
        )
        if result and result[-1][1] >= a:
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return result


def duration(spans):
    return sum(b - a for a, b in union(spans))


def inside(spans, bounds):
    return union(
        [[max(a, x), min(b, y)] for a, b in spans for x, y in bounds if a < y and b > x]
    )


def subtract(windows, gaps):
    """Даже смежные окна разных монтажных частей остаются разными окнами."""
    out = []
    for a, b in windows:
        for lo, hi in union(gaps):
            if a < lo:
                out.append([a, min(b, lo)])
            a = max(a, hi)
            if a >= b:
                break
        if a < b:
            out.append([a, b])
    return out


def allowed_pair(begin, end, windows):
    """Обе точки измерения и всё между ними должны принадлежать одному окну."""
    return begin <= end and any(a <= begin and end < b for a, b in windows)


def overlap_stats(spans):
    touched = set()
    pairs = edges = 0
    for (i, (a, b)), (j, (c, d)) in combinations(enumerate(spans), 2):
        if a < d and c < b:
            touched.update((i, j))
            pairs += 1
        elif a == d or b == c:
            edges += 1
    return dict(
        count=len(spans),
        in_overlap=len(touched),
        overlap_pairs=pairs,
        adjacent_pairs=edges,
        union_count=len(union(spans)),
        union_ms=duration(spans),
    )


def compare_findings(findings, masks):
    raw = [x["span"] for x in findings if not x["located_elsewhere"]]
    require(union(raw) == masks, "История объединения масок не воспроизводится")
    return dict(
        raw_hits=len(findings),
        ignored_coarse=len(findings) - len(raw),
        used=overlap_stats(raw),
        unique=overlap_stats(sorted(set(map(tuple, raw)))),
        merged=overlap_stats(masks),
    )
