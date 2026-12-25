"""Воспроизвести аудит только на закрытой проверенной поставке. Запускать через python -m."""

import argparse
import csv
import io
import os
import tempfile
from collections import Counter
from pathlib import Path

from . import core as c
from . import duplicates
from . import verify as v
from .core import contained, length, require

RESULT = v.AREA / "v1"
PUBLIC = v.ROOT / "reports/stages/S2-corpus-audit.json"


def listening_record(meta, row, r, proof, review, edges, times):
    code = meta["code"]
    item = v.observations(code, review, proof)
    kind = c.layer(row)
    flags = review["review_flags"].get(code, [])
    bounds, masks = r["bounds"], r["masks"]
    end = bounds[-1][-1]
    for flag, start, stop, description in flags:
        require(
            flag in c.RISKS and c.valid([start, stop], end) and description,
            "Предупреждение " + code,
        )
    policy = c.time_policies(r, flags)
    require(
        review["speed_watch"].get(code)
        == next((f[1:3] for f in flags if f[0] == "speed"), None),
        "Скорость",
    )
    prev = times[code]
    require(
        r["excluded"]
        == prev["excluded_speed"]
        == (not r["analysis"]["natural_dynamics"])
        and prev["masks"] == masks
        and prev["editorial"] == r["analysis"]["exclude_intervals"]
        and prev["wav_sha256"] == r["wav_sha256"],
        "Смена временной политики",
    )
    require(
        [w["span"] for w in prev["windows"]]
        == ([] if r["excluded"] else c.partition(bounds, masks, prev["editorial"])),
        "Старые окна",
    )
    windows = policy["open_windows"]
    c.validate_note(item, r, windows)
    positions = c.annotate_evidence(item, r, windows)
    target = item["role"] if item["role_in_copy"] == "clear" else None
    counts = c.turn_coverage(r, target, windows)
    level, reasons = c.assess(
        item, row["scope"], bool(policy["comment"]), policy["speed"]
    )
    edge_file = v.read(v.EDGE / (code + ".json"))
    checks = edge_file["verification"]
    require(
        checks["input_sha256"] == r["input_pcm_sha256"]
        and checks["wav_sha256"] == r["wav_sha256"]
        and checks["samples"] == 16 * end
        and checks["hidden"] == 16 * length(masks)
        and checks["outside"] == 16 * (end - length(masks))
        and checks["outside_diff"] == checks["nonzero_inside"] == 0,
        "Края не подтверждены",
    )
    require(
        [e["mask"] for e in edge_file["edges"]] == masks
        and edges[code]["muted_ms"] == length(masks)
        and len(masks) == edges[code]["mask_count"],
        "Расхождение количества",
    )
    effects = v.read(v.AREA / "notes" / ("M" + code[1:] + ".json")) if masks else []
    for ix, new in review["recheck_effect"].get(code, {}).items():
        require(set(new) == {"effect", "why"}, "Причина уточнения")
        effects[int(ix)].update(new)
    proposals = review["mask_review"].get(code, [])
    for a, b, reason in proposals:
        require(
            c.valid([a, b], end) and contained([a, b], masks) and reason,
            "Предложение вне маски",
        )
    losses = [
        c.describe_mask(r, edge, e, proposals, target)
        for edge, e in zip(edge_file["edges"], effects, strict=True)
    ]
    require(
        length(masks) + length(windows) + length(policy["comment"]) == end,
        "Баланс времени с советом",
    )
    muted = length(masks)
    return {
        "code": code,
        "id": meta["id"],
        "group": meta["group"],
        "source": "SH",
        "layer": kind,
        "video": row["video_id"],
        "industry": row["sector"],
        "campaign": row["campaign_id"],
        "seller_id": row["seller_id"],
        "author_link": code in {"T17", "T36"},
        "host_note": review["documented_author"].get(code),
        "source_start_ms": round(row["segments"][0]["source_s"][0] * 1000),
        "direction": row["direction_at_seller"],
        "scope": row["scope"],
        "origin": row["origin"],
        "calibration": row["calibration"],
        "duration_ms": end,
        "parts": len(bounds),
        "bounds": bounds,
        "duration_bin": "<60" if end < 60000 else "60–119" if end < 120000 else "120+",
        "mask_bin": "0"
        if muted == 0
        else "(0,25)"
        if muted * 4 < end
        else "[25,50)"
        if muted * 2 < end
        else "50+",
        "mask_count": len(masks),
        "muted_ms": muted,
        "muted_pct": round(muted * 100 / end, 4),
        "longest_ms": max((b - a for a, b in masks), default=0),
        "weak_sides": edges[code]["weak_sides"],
        "loss_masks": sum(h["effect"] == "H" for h in losses),
        "masks": losses,
        "shape": item["shape"],
        "role_in_copy": item["role_in_copy"],
        "seller": target,
        "source_hypothesis": item["role"] if item["role"] != "?" else None,
        "form": item["form"],
        "level": level,
        "reason": reasons,
        "obs": item["obs"],
        "support": positions,
        "heard": item["heard"],
        "loss": item["loss"],
        "risk": item["risk"],
        "proposal": item["proposal"],
        "correction": item.get("basis"),
        "flags": flags,
        "copy_alert": any(x[0] in ("location", "comment") for x in flags),
        "music_flag": any("music" in t["flags"] for t in r["turns"]),
        "sha256": row["sha256"],
        "wav_sha256": r["wav_sha256"],
        "record_sha256": v.checksum(v.PREV / code / "record.json"),
        "open_ms": length(windows),
        "timing_ms": length(policy["timing"]),
        "strict_ms": length(policy["strict"]),
        "timing_policy": policy,
        "previous_ms": policy["previous_ms"],
        **counts,
    }


def other_record(meta, row, proof, review, ib):
    code = meta["code"]
    base = {
        "code": code,
        "id": meta["id"],
        "group": meta["group"],
        "duration_ms": meta["bounds"][-1][1],
        "parts": len(meta["bounds"]),
        "source": "SH" if meta["kind"] == "context" else "IB",
    }
    if meta["kind"] == "context":
        item = v.observations(code, review, proof)
        require(
            c.layer(row) == item["form"] == "context" and item["obs"] == "X" * 9,
            "Справочный контакт",
        )
        return {
            **base,
            "source_start_ms": round(row["segments"][0]["source_s"][0] * 1000),
            "layer": "context",
            "level": "context",
            "heard": item["heard"],
            "loss": item["loss"],
            "sha256": row["sha256"],
        }
    hint = v.read(v.ROOT / "research/features/pilot_roles.json")["calls"][meta["id"]]
    require(
        meta["kind"] == "calibration" and ib[code]["seller"] == hint["seller"],
        "Проверьте канал IB",
    )
    return {
        **base,
        "layer": "tech",
        "level": "technical",
        "channel": ib[code]["seller"],
        "heard": ib[code]["details"],
        "listen": proof["spans"]["0"],
        "sha256": meta["listen"],
        "duration_samples": round(row["duration_s"] * 16000),
        "loss": "Контроль фрагментов обоих каналов. Проверяемой копии для независимой передачи нет.",
    }


def check_previous(rows):
    graph = v.read(v.PREV.parent / "dependencies/graph.json")
    require(graph["protected_test"] is False, "Изменился статус групп")
    components = graph["SH"]["components"]
    for key, fields in (
        ("episode", ["group"]),
        ("campaign", ["group", "campaign"]),
        ("actor", ["group", "campaign", "seller_id"]),
        ("publication", ["group", "campaign", "seller_id", "video"]),
    ):
        by = c.components(rows, fields)
        actual = {
            frozenset(r["id"] for r in rows if by[r["code"]] == name)
            for name in set(by.values())
        }
        ids = {r["id"] for r in rows}
        expected = {
            frozenset(set(part) & ids) for part in components[key] if set(part) & ids
        }
        require(actual == expected, "Состав компонент " + key)
    with (v.PREV / "inputs/exposure.csv").open(encoding="utf-8-sig") as file:
        prior = list(csv.DictReader(file))
    require(
        len(prior) == 53
        and all(r["protected_test"] == "False" for r in prior)
        and {r["code"] for r in prior} == {f"T{i:02}" for i in range(53)},
        "Сверить историю просмотра",
    )


def cz_status():
    with (v.DATA / "source_registry.csv").open(encoding="utf-8-sig") as file:
        (entry,) = [r for r in csv.DictReader(file) if r["id"] == "CZ"]
    checks = []
    for p in sorted((v.AREA / "checks").glob("*.http")):
        timestamp, message, line = p.read_text().splitlines()
        url, status, tunnel = line.split()
        require(
            url == entry["primary_url"] + p.stem
            and status == "000"
            and tunnel == "tunnel=403"
            and "CONNECT" in message,
            "Нужна новая проверка CZ",
        )
        checks.append(
            {
                "utc": timestamp,
                "url": url,
                "proxy_connect": 403,
                "publisher_status": None,
            }
        )
    require(
        len(checks) == 2 and entry["rights_url"] in {x["url"] for x in checks},
        "Неполная проверка CZ",
    )
    return {
        "checked": checks,
        "received": 0,
        "unique_available": None,
        "permission": "unverified",
        "status": "hold",
    }


def screen(raw, turns, review, proofs):
    positive = duplicates.control(raw["T00"][0])
    require(len(positive["matched_pairs"]) == 1, "Положительный контроль повторов")
    found = duplicates.screening(raw)
    require(
        found["inter_record_pairs"] == len(raw) * (len(raw) - 1) // 2,
        "Не все пары проверены",
    )
    require(
        not found["matched_pairs"],
        "Новая зависимость. Требуется отдельный разбор до расчётов.",
    )
    text = duplicates.repeated_text(turns)
    for pair, obs in zip(text, review["duplicate_check"], strict=True):
        require(
            pair["codes"] == obs["codes"] and obs["comment"],
            "Повтор текста без разбора",
        )
        for code, span in zip(pair["codes"], pair["example_ms"], strict=True):
            require(
                contained(span, proofs[code]["additional"]["source"]),
                "Повтор не сверен с оригиналом",
            )
        pair["review"] = obs["comment"]
    return {**found, "control": positive, "shared_text": text}


def summarise(main, others, proofs, dupes, cz):
    c.graph_map(main)
    check_previous(main)
    roles = Counter(r["seller"] for r in main if r["seller"])
    masks = [m for r in main for m in r["masks"]]
    first = Counter(
        r["first_whole_voice"] for r in main if r["first_matches"] is not None
    )
    info = [r for r in others if r["layer"] == "tech"]
    support = [x for r in main for x in r["support"] if x["state"] == "E"]
    require(
        sum(len(r["masks"]) for r in main) == len(masks)
        and len(roles) > 0
        and len(info) == 5,
        "Неполный аудит",
    )
    counts = c.strata_summary(main)
    total = counts["total"]
    publication = {
        vid: {
            "n": len(rows),
            "groups": len({r["group"] for r in rows}),
            "layers": dict(Counter(r["layer"] for r in rows)),
            "levels": dict(Counter(r["level"] for r in rows)),
            "duration_ms": sum(r["duration_ms"] for r in rows),
            "muted_ms": sum(r["muted_ms"] for r in rows),
        }
        for vid in sorted({r["video"] for r in main})
        if (rows := [r for r in main if r["video"] == vid])
    }
    duplicate_report = {
        k: value
        for k, value in dupes.items()
        if k not in ("control", "shared_text", "matched_pairs")
    }
    duplicate_report.update(
        matched_pairs=len(dupes["matched_pairs"]),
        shifted_control=dupes["control"]["matched_pairs"][0]["correlation"],
        repeated_word_pairs=len(dupes["shared_text"]),
        word_matches=sum(x["shared_windows"] for x in dupes["shared_text"]),
    )
    visibility = c.matrix(main)
    summary = {
        "version": c.VERSION,
        "base": c.BASE_COMMIT,
        "analysis_lock": v.LOCK,
        "derived": "owner-derived-1",
        "evidence_sha256": v.EVIDENCE_SHA,
        "n_rows": len(main) + len(others),
        "sh": counts,
        "cz": cz,
        "context_records": sum(r["level"] == "context" for r in others),
        "context_ms": sum(r["duration_ms"] for r in others if r["level"] == "context"),
        "ib": {
            "pairs": len(info),
            "frames_per_side": sum(t["duration_samples"] for t in info),
            "reviewed_ms_per_side": sum(length(t["listen"]) for t in info),
        },
        "audio": {
            "sides": len(masks) * 2,
            "parts": sum(r["parts"] for r in main),
            "copy_reviewed_ms": sum(
                length(proofs[r["code"]]["spans"]["copy"]) for r in main
            ),
            "first_source_reviewed_ms": sum(
                length(proofs[r["code"]]["spans"].get("source", [])) for r in main
            ),
            "source_reviewed_ms": sum(
                length(
                    proofs[r["code"]]["spans"].get("source", [])
                    + proofs[r["code"]]["additional"].get("source", [])
                )
                for r in main
            ),
            "copy_samples": 16 * total["duration_ms"],
            "muted_samples": 16 * total["blocked_ms"],
            "unmuted_samples": 16 * (total["duration_ms"] - total["blocked_ms"]),
            "outside_diff": 0,
            "nonzero_inside": 0,
            "specific_holds": sum(r["copy_alert"] for r in main),
            "masked_spans_replayed": len(masks),
            "weak_sides": sum(r["weak_sides"] for r in main),
            "masked_effects": dict(Counter(m["effect"] for m in masks)),
            "high_losses_by_topic": dict(
                Counter(m["topic"] for m in masks if m["effect"] == "H")
            ),
            "proposed_checks": sum(len(m["potential_review"]) for m in masks),
            "affected_copies": sum(
                any(m["potential_review"] for m in r["masks"]) for r in main
            ),
        },
        "visible_roles": dict(roles),
        "first_complete_voice": dict(first),
        "duplicates": duplicate_report,
        "risks": c.risk_stats(main),
        "selection": c.qualification(main),
        "common_cells": c.comparable_cells(main),
        "by_unit": c.support_by_unit(main),
        "visibility": visibility,
        "visibility_contact": c.matrix([r for r in main if r["level"] == "contact"]),
        "complete_pair_check": {
            "open_cells": len(support),
            "two_intact_turns": sum(
                any(y["whole_on_both"] for y in x["spans"]) for x in support
            ),
        },
        "development_only": True,
        "protected_test": False,
        "released": 0,
        "expert_forms": 0,
        "human_qc_issued": 0,
    }
    return summary, publication


def collect(decode):
    v.verify_inventory(v.EVIDENCE_SHA)
    review = v.read(v.AREA / "notes/final.json")
    ib = v.read(v.AREA / "notes/ib.json")
    edges = {x["code"]: x for x in v.read(v.EDGE / "risk.json")}
    times = v.read(v.EDGE / "timing.json")
    proofs = {}
    raw = {}
    turns = {}
    main = []
    others = []
    for meta, row, r in v.base_records():
        code = meta["code"]
        blobs = v.audio(meta, row, r, decode)
        proof = v.listen_log(meta, blobs, r["masks"] if r else [])
        proofs[code] = proof
        if meta["kind"] != "calibration":
            raw[code] = (blobs["source"][1], meta["bounds"])
            turns[code] = (r or meta)["turns"]
        if r:
            main.append(listening_record(meta, row, r, proof, review, edges, times))
        else:
            others.append(other_record(meta, row, proof, review, ib))
    require(
        len(main) == 47
        and len(others) == 6
        and set(edges) == set(times) == {r["code"] for r in main},
        "Набор контактов",
    )
    dupes = screen(raw, turns, review, proofs)
    cz = cz_status()
    summary, pubs = summarise(main, others, proofs, dupes, cz)
    v.verify_inventory(v.EVIDENCE_SHA)
    v.verify_bases()
    return {
        "summary": summary,
        "records": main + others,
        "publication": pubs,
        "duplicates": dupes,
        "proofs": proofs,
    }


def safe_text(value):
    if isinstance(value, list):
        value = " | ".join(str(x) for x in value)
    # Нейтральная строка для электронных таблиц, даже при открытии CSV вручную.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_bytes(rows):
    require(rows, "Пустая таблица")
    out = io.StringIO(newline="")
    writer = csv.DictWriter(
        out, fieldnames=rows[0].keys(), delimiter=";", lineterminator="\r\n"
    )
    writer.writeheader()
    for r in rows:
        require(r.keys() == rows[0].keys(), "Неравномерная схема таблицы")
        writer.writerow({k: safe_text(val) for k, val in r.items()})
    return out.getvalue().encode("utf-8-sig")


def tables(data):
    registry = []
    support = []
    masks = []
    checks = []
    time = []
    for row in data["records"]:
        code = row["code"]
        base = {
            k: row.get(k)
            for k in (
                "code",
                "source",
                "id",
                "group",
                "layer",
                "level",
                "form",
                "role_in_copy",
                "seller",
                "source_hypothesis",
                "channel",
                "order",
                "in_group",
                "parts",
                "scope",
                "calibration",
                "duration_ms",
                "muted_ms",
                "muted_pct",
                "longest_ms",
                "weak_sides",
                "mask_count",
                "loss_masks",
                "shape",
                "seller_whole",
                "seller_turns",
                "seller_open_ms",
                "seller_ms",
                "timing_ms",
                "strict_ms",
                "component",
                "documented_component",
                "hypothetical_component",
                "industry",
                "direction",
                "video",
                "campaign",
                "seller_id",
                "copy_alert",
                "reason",
                "heard",
                "loss",
                "risk",
                "proposal",
                "wav_sha256",
                "sha256",
            )
        }
        base.update(
            {
                field + "_visibility": row["obs"][idx] if "obs" in row else None
                for idx, field in enumerate(c.FIELDS)
            }
        )
        registry.append(base)
        for pos in row.get("support", []):
            for anchor in pos["spans"] or [None]:
                support.append(
                    {
                        "code": code,
                        "field": pos["field"],
                        "visibility": pos["state"],
                        "part": anchor["part"] if anchor else None,
                        "start_ms": anchor["span"][0] if anchor else None,
                        "end_ms": anchor["span"][1] if anchor else None,
                        "both_voices": anchor["both"] if anchor else None,
                        "both_whole": anchor["whole_on_both"] if anchor else None,
                    }
                )
        for j, m in enumerate(row.get("masks", []), 1):
            masks.append(
                {
                    "code": code,
                    "mask": j,
                    "start_ms": m["span"][0],
                    "end_ms": m["span"][1],
                    "parts": m["parts"],
                    "reasons": sorted(m["causes"]),
                    "effect": m["effect"],
                    "topic": m["topic"],
                    "note": m["why"],
                    "speech_ms": m["speech_ms"],
                    "seller_ms": m["seller_ms"],
                    "before": m["left"],
                    "after": m["right"],
                    "before_ms": m["left_ms"],
                    "after_ms": m["right_ms"],
                }
            )
            for suggestion in m["potential_review"]:
                checks.append(
                    {
                        "code": code,
                        "source": "source",
                        "mask": j,
                        "flag": "check_only",
                        "start_ms": suggestion["span"][0],
                        "end_ms": suggestion["span"][1],
                        "note": suggestion["note"],
                    }
                )
        for kind, start, end, note in row.get("flags", []):
            checks.append(
                {
                    "code": code,
                    "source": "source"
                    if not c.contained(
                        [start, end], row["timing_policy"]["open_windows"]
                    )
                    and kind == "background"
                    else "copy",
                    "mask": None,
                    "flag": kind,
                    "start_ms": start,
                    "end_ms": end,
                    "note": note,
                }
            )
        if "timing_policy" in row:
            for subset in ("open_windows", "timing", "strict"):
                # Нулевой набор окон хранится явно, чтобы исключение не трактовалось как отсутствие запрета.
                for span in row["timing_policy"][subset] or [None]:
                    time.append(
                        {
                            "code": code,
                            "policy": subset,
                            "part": next(
                                (
                                    i
                                    for i, p in enumerate(row["bounds"], 1)
                                    if span and contained(span, [p])
                                ),
                                None,
                            ),
                            "start_ms": span[0] if span else None,
                            "end_ms": span[1] if span else None,
                            "empty": span is None,
                        }
                    )
    return {
        "register": registry,
        "visibility": support,
        "masks": masks,
        "checks": checks,
        "windows": time,
    }


def payload(data):
    outputs = {
        "registry.json": v.encode({k: w for k, w in data.items() if k != "proofs"}),
        "receipts.json": v.encode(data["proofs"]),
        "summary.json": v.encode(data["summary"]),
    }
    outputs.update(
        {name + ".csv": csv_bytes(rows) for name, rows in tables(data).items()}
    )
    outputs["SHA256SUMS.txt"] = "".join(
        f"{v.digest(outputs[k])}  {k}\n" for k in sorted(outputs)
    ).encode()
    return outputs


def publish(dest, files, check):
    """Без выбора произвольной директории через CLI. Новый каталог создаётся целиком или не создаётся."""
    require(
        dest.parent.resolve() == dest.parent and not dest.is_symlink(),
        "Ссылка на каталог",
    )
    require(
        all(Path(k).name == k and k not in {".", ".."} for k in files), "Имя результата"
    )
    if dest.exists() or check:
        require(
            dest.is_dir() and sorted(p.name for p in dest.iterdir()) == sorted(files),
            "Состав версии " + dest.name,
        )
        for name, content in files.items():
            path = dest / name
            require(
                not path.is_symlink()
                and path.is_file()
                and path.read_bytes() == content,
                "Не совпадает " + name,
            )
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staging = Path(tmp) / "pending"
        staging.mkdir(mode=0o700)
        for name, content in files.items():
            with (staging / name).open("xb") as out:
                out.write(content)
        require(not dest.exists(), "Конфликт версий")
        staging.rename(dest)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--check",
        action="store_true",
        help="Сверить закрытый результат и агрегаты в Git без записи",
    )
    cli.add_argument(
        "--decode",
        action="store_true",
        help="Заново декодировать 48 исходных FLAC и сверить PCM",
    )
    opts = cli.parse_args()
    data = collect(opts.decode)
    files = payload(data)
    publish(RESULT, files, opts.check)
    if opts.check:
        require(
            PUBLIC.read_bytes() == files["summary.json"], "Открытый агрегат отличается"
        )
    print(
        c.VERSION,
        "decode" if opts.decode else "preverified",
        len(data["records"]),
        "rows,",
        len(files),
        "files, SHA-256 summary",
        v.digest(files["summary.json"]),
    )


if __name__ == "__main__":
    main()
