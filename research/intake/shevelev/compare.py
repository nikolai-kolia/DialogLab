"""Безопасная интервальная ведомость. Сходство разбиений не измеряет правильность диаризации."""

import argparse
from collections import Counter, defaultdict
import csv
from itertools import permutations
import json
from pathlib import Path
from intake import ROOT, load_batch, require, sha


def differences(auto, two, duration):
    # Sweep exact boundaries; overlaps count as coverage but never enter the
    # one-to-one label comparison. IDs are local to a mode and segment.
    changes = defaultdict(list)
    ids = [set(), set()]
    for m, intervals in enumerate((auto, two)):
        for t in intervals:
            a = max(0, t["start_s"])
            b = min(t["end_s"], duration)
            if a >= b:
                continue
            k = t["cluster"]
            changes[a].append((m, k, 1))
            changes[b].append((m, k, -1))
            ids[m].add(k)
    bounds = sorted({0.0, duration, *changes})
    counts = [Counter(), Counter()]
    coverage = [0.0, 0.0]
    overlap = [0.0, 0.0]
    amount = [Counter(), Counter()]
    pairs = Counter()
    different_activity = 0.0
    for a, b in zip(bounds, bounds[1:]):
        for m, k, delta in changes[a]:
            counts[m][k] += delta
        speakers = [{k for k, n in c.items() if n > 0} for c in counts]
        dt = b - a
        for m, active in enumerate(speakers):
            if active:
                coverage[m] += dt
            if len(active) > 1:
                overlap[m] += dt
            for k in active:
                amount[m][k] += dt
        if bool(speakers[0]) != bool(speakers[1]):
            different_activity += dt
        if len(speakers[0]) == len(speakers[1]) == 1:
            pairs[(next(iter(speakers[0])), next(iter(speakers[1])))] += dt
    require(len(ids[1]) <= 2, "Режим K=2 вернул больше двух кластеров")
    # At most two positions in the permutation, even for many automatic labels.
    fixed = sorted(ids[1])
    available = [*sorted(ids[0]), *([None] * max(0, len(fixed) - len(ids[0])))]
    best = max(
        (
            sum(pairs[(u, v)] for u, v in zip(order, fixed))
            for order in permutations(available, len(fixed))
        ),
        default=0.0,
    )
    matched = sum(pairs.values())
    second = sorted(amount[1].values(), reverse=True)
    return dict(
        auto_k=len(ids[0]),
        two_k=len(fixed),
        auto_union_s=round(coverage[0], 3),
        two_union_s=round(coverage[1], 3),
        auto_overlap_s=round(overlap[0], 3),
        two_overlap_s=round(overlap[1], 3),
        activity_symmetric_difference_s=round(different_activity, 3),
        joint_single_s=round(matched, 3),
        unmatched_after_permutation_s=round(max(0, matched - best), 3),
        two_smaller_cluster_s=round(second[1], 3) if len(second) == 2 else None,
    )


def report(batch, target):
    receipt, rows, edits = load_batch(batch)
    require(
        set(rows) == set(receipt["checked_ids"]),
        "Для сводки S2-data нужна полная партия",
    )
    rh = sha(batch / "receipt.json")
    results = []
    for cid, row in sorted(rows.items()):
        path = (
            ROOT / "data/interim/shevelev" / batch.name / "analysis" / (cid + ".json")
        )
        analysis = json.loads(path.read_bytes())
        require(
            analysis["source_sha256"] == row["sha256"]
            and analysis["input_receipt"] == rh
            and analysis["call_id"] == cid
            and analysis["versions"]["clustering_modes"] == [-1, 2],
            "Неверная версия анализа",
        )
        for edit, p in zip(edits[cid], analysis["parts"], strict=True):
            require(int(edit["segment"]) == p["segment"], "Порядок интервалов")
            duration = (
                int(edit["clip_end_frame_exclusive"]) - int(edit["clip_start_frame"])
            ) / row["sample_rate_hz"]
            r = dict(
                call_id=cid,
                case_group=row["case_group"],
                kind=row["path"].split("/")[0],
                segment=p["segment"],
                duration_s=round(duration, 3),
                asr_windows=len(p["asr_windows"]),
                empty_asr_windows=sum(not w["text"].strip() for w in p["asr_windows"]),
            )
            notes = []
            if row["scope"] == "excerpt_speed":
                require(
                    p["anonymous_clusters"] is None and p["two_clusters"] is None,
                    "Ожидался пропуск ускоренного фрагмента",
                )
                r.update({k: None for k in differences([], [], duration)})
                notes.append("excluded_speed")
            else:
                r.update(
                    differences(p["anonymous_clusters"], p["two_clusters"], duration)
                )
                if r["auto_k"] != 2:
                    notes.append("auto_k_differs_from_two")
                if r["two_k"] != 2:
                    notes.append("two_not_observed")
                if r["two_smaller_cluster_s"] is not None and r[
                    "two_smaller_cluster_s"
                ] < max(1.0, 0.05 * r["two_union_s"]):
                    notes.append("small_second_cluster")
                if r["joint_single_s"] == 0:
                    notes.append("no_joint_single_speech")
            if r["kind"] == "context":
                notes.append("context_only")
            if len(edits[cid]) > 1:
                notes.append("reset_at_edit")
            r["manual_review_flags"] = "|".join(notes)
            results.append(r)
    with target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch", type=Path, required=True)
    p.add_argument(
        "--output", type=Path, default=ROOT / "research/data/shevelev_diarization.csv"
    )
    a = p.parse_args()
    print(len(report(a.batch, a.output)), "интервалов")
