"""Read-only сверка закрытых входов. Звук и персональные данные не экспортируются."""

import csv
import json
import struct
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from ..corpus_audit import verify as v
from ..corpus_audit.core import contained, length, merge, partition, require, valid
from ..corpus_audit.verify import checked, checksum, digest, read
from .plans import CAL, VERSION

ROOT = v.ROOT
BASE = "32384ba513058b8d8a899811224ce49b56f79dc1"
AREA = ROOT / "private/S2-corpus-audit-v2"
OLD = v.AREA / "v1"
NEW = AREA / "input"
NEST = AREA / "nested"
OBS = AREA / "observations"
CHECK = AREA / "checks"
PAIR = ROOT / "private/S2-edges/delivery/Owner-T00-T01.zip"
PINS = {
    "outer": "430359bdc4c692814ba4b5a8a4af82557284f63a0787c62bde015bc6c8a68607",
    "inner": "939fdc3ebf132d125a0dfa1bfa4121e167fd76e7c6b6af3e51c7b3bdce163540",
    "v1": "5b958724b8788ee4ce415de69447c336cb081c1e5fff990cfe2c6b2d969fd21b",
    "evidence": "c93786e14433feee55113cf5f631cd025397e1f5c45968b61d0e42e72db27698",
    "pair": "b74cce8ba834f1464714bec6fe31b630b038afdb9e682a0c1a2dfb55d7a91cec",
    "rubric": v.PINS["research/annotation/rubric.md"],
    "v1_evidence": v.EVIDENCE_SHA,
    "dl-full-1": v.LOCK,
}
SECTIONS = {"seller": "sell", "shopper": "probe", "reserve": "reserve"}


def manifest(path, folder, expected):
    checked(path, expected)
    with zipfile.ZipFile(path) as z:
        want = {
            s.split()[1]: s.split()[0]
            for s in z.read("SHA256SUMS.txt").decode().splitlines()
        }
        require(
            set(z.namelist())
            == set(want) | {"SHA256SUMS.txt"}
            == {p.name for p in folder.iterdir()}
            and len(z.namelist()) == len(want) + 1,
            "Состав ZIP",
        )
        for name in z.namelist():
            require(
                Path(name).name == name
                and not (folder / name).is_symlink()
                and (folder / name).read_bytes() == z.read(name),
                "Файл из ZIP",
            )
            if name in want:
                checked(folder / name, want[name])
    return len(want)


def inputs():
    require(AREA.resolve() == AREA and OLD.resolve() == OLD, "Путь")
    require(
        manifest(AREA / "DialogLab_S2_Audit_v2.zip", NEW, PINS["outer"]) == 6
        and manifest(NEW / "DialogLab_S2_Audit.zip", NEST, PINS["inner"]) == 5,
        "Вложения",
    )
    checked(AREA / "evidence.json", PINS["evidence"])
    inventory = read(AREA / "evidence.json")
    require(
        inventory
        == {
            f.relative_to(AREA).as_posix(): checksum(f)
            for folder in (CHECK, OBS)
            for f in folder.iterdir()
            if f.is_file() and not f.is_symlink()
        },
        "Изменены контрольные измерения",
    )
    v.verify_inventory(v.EVIDENCE_SHA)
    checked(OLD / "registry.json", PINS["v1"])
    checked(PAIR, PINS["pair"])
    before = read(CHECK / "previous.json")
    for relative, h in before.items():
        path = ROOT / relative
        require(
            path.resolve() == path and path.is_relative_to(ROOT),
            "Вход вне рабочей папки",
        )
        checked(path, h)
    expected = read(NEST / "preflight_result.json")
    got = read(CHECK / "preflight.json")
    require(
        got["audio_check"] == "not requested"
        and {k: v for k, v in got.items() if k != "audio_check"}
        == {
            k: v
            for k, v in expected.items()
            if k not in ("local_preview_check", "audio_check")
        },
        "Различаются обязательные поля preflight",
    )
    require(
        read(CHECK / "plan.json") == read(NEW / "scenarios.json")
        and read(CHECK / "plan.json")["ref"]
        == read(NEW / "baseline.json")["commit"]
        == BASE,
        "Сценарии или ревизия изменились",
    )
    return {
        "pins": PINS,
        "entries_old": len(before),
        "entries_v1": len(read(v.AREA / "evidence.sha256.json")),
        "entries_new": len(inventory),
        "archive_entries": [6, 5],
        "base": BASE,
        "previous_hash": checksum(CHECK / "previous.json"),
        "plan_equals": checksum(CHECK / "plan.json")
        == checksum(NEW / "scenarios.json"),
        "preflight": got,
        "optional_fields_not_repeated": ["audio_check", "local_preview_check"],
    }


def verify_sh(row, item, record):
    for k, j in (
        ("code", "code"),
        ("call_id", "id"),
        ("episode", "group"),
        ("direction", "direction"),
        ("sector", "industry"),
        ("scope", "scope"),
        ("origin", "origin"),
        ("parts", "parts"),
        ("source_sha256", "sha256"),
    ):
        require(item[k] == row[j], f"{row['code']} {k}")
    require(
        SECTIONS[item["group"]] == row["layer"]
        and item["duration_cs"] * 10 == row["duration_ms"]
        and record["bounds"] == row["bounds"]
        and record["wav_sha256"] == row["wav_sha256"],
        "Не совпадает слой, длительность или версия",
    )
    masks = record["masks"]
    require(
        masks == merge(masks) == [m["span"] for m in row["masks"]]
        and all(valid(s, row["duration_ms"]) for s in masks)
        and sum(b - a for a, b in masks) == row["muted_ms"]
        and row["open_ms"] + length(masks + row["timing_policy"]["comment"])
        == row["duration_ms"],
        "Маски",
    )
    for k, value in [
        ("mask_share_pct_reported", row["muted_pct"]),
        ("mask_s_reported", row["muted_ms"] / 1000),
    ]:
        require(
            item[k] is None or abs(item[k] - value) < 0.0051, "Маски из старой сводки"
        )
    policy = row["timing_policy"]
    require(
        policy["open_windows"] == partition(row["bounds"], masks, policy["comment"]),
        "Открытые окна",
    )
    for key in ("timing", "strict"):
        require(
            all(
                contained(s, policy["open_windows"])
                and contained(s, row["bounds"])
                and not any(max(s[0], a) < min(s[1], b) for a, b in policy["comment"])
                for s in policy[key]
            )
            and (not policy["speed"] or not policy[key])
            and length(policy[key]) == row[key + "_ms"],
            "Недопустимое временное окно",
        )
    check = read(v.EDGE / (row["code"] + ".json"))["verification"]
    require(
        check["input_sha256"] == record["input_pcm_sha256"]
        and check["wav_sha256"] == record["wav_sha256"]
        and check["samples"] == row["duration_ms"] * 16
        and check["hidden"] == row["muted_ms"] * 16
        and check["outside"] == (row["duration_ms"] - row["muted_ms"]) * 16
        and check["nonzero_inside"] == check["outside_diff"] == 0,
        "Нет согласованной квитанции PCM",
    )
    return check


def source_links(records, snapshot):
    idx = {r["code"]: r for r in snapshot["SH"]}
    require(
        len(idx) == len(snapshot["SH"]) == 47
        and len(records) == len({r["id"] for r in records}) == 53,
        "Размер или ID",
    )
    receipts = read(OLD / "receipts.json")
    main = {}
    verify = {}
    for i, (meta, catalog, rec) in enumerate(v.base_records()):
        r = records[i]
        t = r["code"]
        require(
            t == f"T{i:02}" == meta["code"]
            and r["id"] == meta["id"]
            and r["group"] == meta["group"],
            "Нарушена связь",
        )
        data = read(v.IN / t / "record.json")
        require(
            data["sha"] == meta["sha"] == ([r["sha256"]] if i < 48 else r["sha256"])
            and len(data["paths"]) == len(meta["sha"]),
            "Источник",
        )
        for file, h in zip(data["paths"], data["sha"], strict=True):
            f = ROOT / file
            require(
                f.resolve() == f and f.is_relative_to(ROOT / "data/raw"),
                "Путь первичных данных",
            )
            checked(f, h)
        if i < 47:
            require(
                rec is not None
                and checksum(v.PREV / t / "record.json") == r["record_sha256"]
                and receipts[t]["spans"]["copy"] == [[0, r["duration_ms"]]],
                "Неполная квитанция v1",
            )
            verify[t] = verify_sh(r, idx[t], rec)
            main[t] = {
                "queue": idx[t]["queue"],
                "source_pcm": rec["input_pcm_sha256"],
                "old_analysis": rec["oldsha"],
                "v1_receipt": receipts[t]["receipt"],
            }
        else:
            require(
                rec is None
                and t not in idx
                and r["layer"] == ("context" if i == 47 else "tech"),
                "Контрольные материалы",
            )
    require(
        set(main) == set(idx)
        and len({r["group"] for r in records[:47]}) == 42
        and records[47]["group"] == records[29]["group"]
        and records[47]["id"] != records[29]["id"],
        "Неполная связь или C0",
    )
    with zipfile.ZipFile(PAIR) as z:
        m = json.loads(z.read("MASKS.json"))
        require(
            m["version"] == VERSION
            and m["dl_full_1_lock"] == v.LOCK
            and set(m["records"]) == set(CAL),
            "Поставка калибровки",
        )
        for t in CAL:
            r = records[int(t[1:])]
            h = m["records"][t]
            require(
                digest(z.read(t + ".wav")) == r["wav_sha256"]
                and h["masks_ms"] == [x["span"] for x in r["masks"]]
                and h["duration_ms"] == r["duration_ms"]
                and h["parts_ms"] == r["bounds"]
                and h["case_group"] == r["group"]
                and h["call_id"] == r["id"],
                "Пара не совпала",
            )
    return main, verify


def blob(t, src, r, pcm):
    require(src in ("copy", "source"), "Тип WAV")
    target = v.PREV / t / "candidate.wav" if src == "copy" else v.IN / t / "0.wav"
    h = (
        r["wav_sha256"]
        if src == "copy"
        else read(v.IN / t / "record.json")["listen"][0]
    )
    checked(target, h)
    raw = v.pcm(target.read_bytes())
    require(
        len(raw) == r["duration_ms"] * 32 and (src == "copy" or digest(raw) == pcm),
        "Проверка PCM",
    )
    return h, raw


def nzc(raw):
    return sum(a != 0 for (a,) in struct.iter_unpack("<h", raw))


def compare(raw, source, span, masks):
    a, b = span
    require(valid(span, len(raw) // 32), "Интервал замера")
    x = raw[32 * a : 32 * b]
    y = source[32 * a : 32 * b]
    shadow = contained(span, masks)
    require(
        (shadow and not any(x))
        or (not shadow and x == y and not any(max(a, i) < min(b, j) for i, j in masks)),
        "Дефект копии или смешанная зона",
    )
    return {
        "span": span,
        "inside": shadow,
        "samples": (b - a) * 16,
        "copy_nonzero": nzc(x),
        "source_nonzero": nzc(y),
        "identical": x == y,
        "copy_pcm": digest(x),
        "source_pcm": digest(y),
    }


FOCUS = {
    "T00": [
        (0, 36000),
        (54910, 59380),
        (60210, 66420),
        (54910, 66420),
        (128910, 148590),
        (148590, 157610),
    ],
    "T01": [
        (33430, 34980),
        (34980, 35050),
        (35050, 43950),
        (37800, 38800),
        (41000, 43950),
        (43950, 46530),
    ],
    "T07": [
        (83450, 91830),
        (91830, 103170),
        (103170, 105220),
        (105220, 111750),
        (111750, 113410),
    ],
    "T04": [(16400, 18550)],
    "T05": [(109700, 114450), (114450, 115100)],
}


def listening(lookup, links):
    notes = read(OBS / "notes.json")
    receipts = []
    measurements = {}
    focus = read(v.EDGE / "priority.json")
    require(
        [(r["card"], r["code"]) for r in focus]
        == [("Q07", "T00"), ("Q08", "T01"), ("Q09", "T07")],
        "Фокус Quick9",
    )
    for item in focus:
        r = lookup[item["code"]]
        require(
            item["mask"] in [s["span"] for s in r["masks"]]
            and item["mask_nonzero"] == 0
            and item["preview_diff"] == 0,
            "Связь с краями",
        )
    for t in notes:
        r = lookup[t]
        pcm = links[t]["source_pcm"]
        masks = [m["span"] for m in r["masks"]]
        sources = {}
        lines = (OBS / (t + ".jsonl")).read_text(encoding="utf-8").splitlines()
        for line in lines:
            x = json.loads(line)
            key = x["source"]
            if key not in sources:
                sources[key] = blob(t, key, r, pcm)
            h, raw = sources[key]
            a, b = x["span"]
            require(
                x["code"] == t
                and valid([a, b], x["length"])
                and x["length"] == r["duration_ms"]
                and x["sha256"] == h
                and x["pcm"] == digest(raw[32 * a : 32 * b])
                and x["bytes"] == 44 + 32 * (b - a)
                and datetime.fromisoformat(x["utc"]).tzinfo is not None,
                "Неточное воспроизведение фрагмента " + t,
            )
            receipts.append(x)
        if t in FOCUS:
            # Привязка только выбранных зон к сохранённому трижды проверенному источнику.
            for src in ("source", "copy"):
                if src not in sources:
                    sources[src] = blob(t, src, r, pcm)
            measurements[t] = [
                compare(sources["copy"][1], sources["source"][1], list(span), masks)
                for span in FOCUS[t]
            ]
    require(
        set(notes)
        == {p.stem for p in OBS.glob("*.jsonl")}
        == {x["code"] for x in receipts}
        and len(notes) == 20
        and set(FOCUS) <= set(notes),
        "Опись прослушиваний",
    )
    old = []
    with (OLD / "checks.csv").open(encoding="utf-8-sig") as f:
        for x in csv.DictReader(f, delimiter=";"):
            s = [int(x["start_ms"]), int(x["end_ms"])]
            t = x["code"]
            require(valid(s, lookup[t]["duration_ms"]), "Старая очередь")
            old.append(
                {
                    "code": t,
                    "span": s,
                    "source": x["source"],
                    "flag": x["flag"],
                    "note": x["note"],
                    "mask": int(x["mask"]) if x["mask"] else None,
                }
            )
    windows = read(OBS / "windows.json")
    for w in windows:
        t = w["code"]
        r = lookup[t]
        a, b = w["span"]
        inner = [
            i for i, m in enumerate(r["masks"], 1) if contained([a, b], [m["span"]])
        ]
        require(
            len(inner) == 1
            and contained([a, b], r["bounds"])
            and any(
                x["code"] == t
                and x["source"] == "source"
                and contained([a, b], [x["span"]])
                for x in receipts
            ),
            "Нет основания окна " + t,
        )
        w.update(
            mask=inner[0],
            masked=r["masks"][inner[0] - 1]["span"],
            version=VERSION,
            potential_K=[j for j in w["potential"] if j != "finish"],
            status="inspect_only" if w["priority"] < 4 else "retain",
            actual_change=None,
            delta_E=None,
        )
        for key in w["potential"]:
            require(
                key in ("finish", *(f"K{i}" for i in range(1, 9)))
                and r["obs"][8 if key == "finish" else int(key[1]) - 1] in "PL",
                "Нет технического пропуска",
            )
    for x in old:
        x["v2_full_span"] = contained(
            x["span"],
            merge(
                [
                    q["span"]
                    for q in receipts
                    if (q["code"], q["source"]) == (x["code"], x["source"])
                ]
            ),
        )
        x["v2_options"] = [
            w["span"]
            for w in windows
            if w["code"] == x["code"]
            and x["source"] == "source"
            and max(w["span"][0], x["span"][0]) < min(w["span"][1], x["span"][1])
        ]
    stats = {}
    for src in ("copy", "source"):
        subset = [x for x in receipts if x["source"] == src]
        stats[src] = {
            "files": len({x["code"] for x in subset}),
            "clips": len(subset),
            "ms": sum(x["span"][1] - x["span"][0] for x in subset),
            "unique_ms": sum(
                length([x["span"] for x in subset if x["code"] == t]) for t in notes
            ),
        }
    return {
        "notes": notes,
        "receipts": receipts,
        "stats": stats,
        "measurements": measurements,
        "controls": focus,
        "from_v1": old,
        "proposals": windows,
    }


def catalogue(snapshot, cards, annotations, network):
    raw = snapshot["CZ"]
    old = {x["id"]: x for x in raw}
    current = cards["cards"]
    ids = {x["id"] for x in current}
    require(
        len(raw) == len(current) == len(ids) == 29
        and ids == set(old) == set(annotations)
        and ids == {f"CZ{i:02}" for i in range(1, 30)},
        "Состав CZ",
    )
    urls = {x["url"] for x in raw}
    net = {u["url"]: u for u in network}
    require(
        set(net) == urls | {cards["catalog"]}
        and len(net) == len(network) == 22
        and all(
            u["connect_status"] == 403
            and u["curl_exit"] == 56
            and u["publisher_http"] is None
            and u["method"] == ("GET" if u["url"] == cards["catalog"] else "HEAD")
            for u in network
        ),
        "Исторический журнал сети",
    )
    records = []
    for c in sorted(current, key=lambda x: x["id"]):
        src = old[c["id"]]
        scope = (
            "recruitment"
            if src["recruitment"]
            else {"business": "B2B", "consumer": "B2C"}[src["section"]]
        )
        related = [
            x["id"]
            for x in current
            if x["project"] == c["project"] and x["id"] != c["id"]
        ]
        require(
            all(
                c[k] == src[k]
                for k in ("id", "number", "project", "url", "topic", "duration_s")
            )
            and c["scope"] == scope
            and c["old_queue"] == src["plan"]
            and 0 < c["duration_s"] <= 90
            and c["catalog_project_count"] == src["project_recordings"]
            and sorted(related) == sorted(c["same_project"]),
            "Различаются снимки " + c["id"],
        )
        require(
            c["audio_verified"] is src["verified_audio"] is False
            and c["stage"] == src["access"] == "metadata_only",
            "Это не приёмка ЦЗ",
        )
        q = annotations[c["id"]]
        require(
            q["order"] in (1, 2, 3)
            and all(q[k] for k in ("history", "analogue", "uncertainty", "goal")),
            "Профиль неопределённости",
        )
        status = (
            "verify_hiring"
            if scope == "recruitment"
            else (
                "separate_retail"
                if scope == "B2C"
                else "linkage"
                if c["catalog_project_count"] > 1
                else "business_hypothesis"
            )
        )
        records.append(
            dict(
                **{k: v for k, v in c.items() if k != "check"},
                **q,
                screen=status,
                catalogue_date=cards["catalog_as_printed"],
                snapshot_date=cards["date"],
                selection="Подборка издателя и фильтр ≤90 с. Состав неслышимого материала неизвестен.",
                text="Редактура возможна. Дословность конкретной карточки не подтверждена.",
                audio_edit=None,
                live_dialogue=None,
                seller_id=None,
                client_id=None,
                offer_role=None,
                direction=None,
                prior_contact_confirmed=None,
                masks=None,
                integrity=None,
                observable=None,
                expert_fit=None,
                audio_received=False,
                publisher_http=None,
                proxy_connect=net[c["url"]]["connect_status"],
                access="metadata_only",
                rights="unknown",
                eligible=False,
            )
        )
    require(
        len({(r["url"], r["topic"], r["number"], r["duration_s"]) for r in records})
        == 29
        and len({r["project"] for r in records}) == 27
        and Counter(c["scope"] for c in records)
        == {"B2B": 25, "B2C": 3, "recruitment": 1}
        and sum(r["duration_s"] for r in records) == 1990,
        "Агрегаты ЦЗ",
    )
    return records


def cz_stats(data):
    def stats(rows):
        return {
            "n": len(rows),
            "projects": len({r["project"] for r in rows}),
            "urls": len({r["url"] for r in rows}),
            "duration_s": sum(r["duration_s"] for r in rows),
        }

    return {
        "all": stats(data),
        "audio_received": 0,
        "by_scope": {
            k: stats([r for r in data if r["scope"] == k])
            for k in ("B2B", "B2C", "recruitment")
        },
        "historic": {
            k: stats([r for r in data if r["old_queue"] == k])
            for k in ("request", "reserve")
        },
        "uncertainty": [stats([r for r in data if r["order"] == i]) for i in (1, 2, 3)],
    }
