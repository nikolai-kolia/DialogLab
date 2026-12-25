"""Автономная проверка поставки владельцу. Python 3.10+, стандартная библиотека, без распаковки."""

import argparse
import hashlib
import io
import itertools
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

ARCHIVE = "DialogLab-S2-Audit-v2.zip"
BOOK = "DialogLab-Audit-v2.xlsx"
PDF = "DialogLab-Audit-v2.pdf"
RUBRIC = "b784a3fe72f363b1ab5604811c8002e5c5950a6cd8f7b99235a6278c1ef2b5fc"
VERSION = "owner-derived-1"
FIELDS = tuple("K" + str(i) for i in range(1, 9)) + ("finish",)
TYPES = (
    "freeze",
    "observability",
    "prediction",
    "primary",
    "resolution",
    "target",
    "timing",
)
STATE = "EPLUNX"


def insist(ok, explanation):
    if not ok:
        raise ValueError(explanation)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def unique(pairs):
    out = {}
    for k, v in pairs:
        insist(k not in out, "Повтор поля JSON")
        out[k] = v
    return out


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def contents(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        insist(
            len(names) == len(set(names)) < 150
            and sum(r.file_size for r in z.infolist()) < 16_000_000,
            "Состав или размер ZIP",
        )
        for s in names:
            insist(
                re.fullmatch(r"[A-Za-z0-9._/-]+", s)
                and not set(s.split("/")) & {"", ".", ".."}
                and (
                    s in (BOOK, PDF, "START_RU.txt", "SHA256SUMS.txt", "VERIFY.py")
                    or s.startswith(("data/", "method/", "evidence/"))
                    and s.endswith((".md", ".json", ".jsonl", ".csv"))
                ),
                "Неожиданное имя",
            )
        blob = {s: z.read(s) for s in names}
    digests = blob.pop("SHA256SUMS.txt").decode().splitlines()
    insist(
        digests == [f"{sha(blob[n])}  {n}" for n in sorted(blob)],
        "SHA-256 внутри архива",
    )
    return blob


def check_schedule(plan, by_id):
    n, k = plan["people"], plan["block"]
    slots = plan["slots"]
    a = plan["all"]
    other = plan["other"]
    ids = plan["ids"]
    cal = plan["calibration"]
    insist(
        n in (4, 5, 6)
        and k in (4, 6)
        and len(slots) == n
        and {s["slot"] for s in slots} == {f"E{i + 1}" for i in range(n)}
        and plan["mode"] == "simulation_only"
        and plan["qc"] == VERSION
        and plan["rubric_sha256"] == RUBRIC
        and plan["rubric"] == "1.1",
        "Схема плана",
    )
    insist(
        n * k == plan["forms"] == 2 * len(set(ids)) == 2 * len(ids) == 2 * a["count"]
        and not set(ids) & {"T04", "T05"}
        and len({by_id[t]["group"] for t in ids}) == a["episodes"] == len(ids)
        and all(
            by_id[t]["layer"] in ("sell", "probe")
            and (by_id[t]["level"] == "contact" or t == plan["partial"] == "T43")
            for t in ids
        ),
        "Недопустимый состав",
    )
    insist(
        plan["wav"] == {t: by_id[t]["wav_sha256"] for t in ids}
        and len(set(plan["wav"].values())) == len(ids),
        "Версии WAV",
    )
    insist(
        Counter(t for s in slots for t in s["ids"]) == {t: 2 for t in ids}
        and len(set(cal)) == len(cal) == 2
        and plan["other_forms"] == n * k - 4
        and all(s["ids"][:2] == cal for s in slots[:2])
        and [s["slot"] for s in slots[:2]] == ["E1", "E2"]
        and all(by_id[t]["layer"] == "sell" for t in cal)
        and all(t in ids and by_id[t]["layer"] == "probe" for t in plan["role_check"]),
        "Две формы на каждый контакт или калибровка",
    )
    links = {}
    for pair in plan["pairs"]:
        for t in pair["ids"]:
            insist(t not in links, "Повтор пары")
            links[t] = pair["pair"]
    insist(
        links == {t: [s["slot"] for s in slots if t in s["ids"]] for t in ids},
        "Отображение пар",
    )
    for section, subset in ((a, ids), (other, [t for t in ids if t not in cal])):
        rows = [by_id[t] for t in subset]
        insist(
            section["count"] == section["episodes"] == len(rows)
            and section["fields"]
            == {f: sum(r["obs"][i] == "E" for r in rows) for i, f in enumerate(FIELDS)}
            and section["E"] == sum(r["obs"][:8].count("E") for r in rows)
            and section["audio_ms"] == sum(r["duration_ms"] for r in rows)
            and section["sell"] == sum(r["layer"] == "sell" for r in rows),
            "E и время",
        )
    for s in slots:
        ms = sum(by_id[t]["duration_ms"] for t in s["ids"])
        sell = sum(by_id[t]["layer"] == "sell" for t in s["ids"])
        insist(
            len(set(s["ids"])) == len(s["ids"]) == k
            and s["audio_ms"] == ms
            and s["sell"] == sell
            and abs(sell - k // 2) <= 1,
            "Слот",
        )
        insist(
            s["central_ms"] == ms * 12 // 10 + (k + 1) * 120000
            and s["plus_minutes_no_brief_ms"] == [ms + k * j * 60000 for j in (1, 2, 3)]
            and s["calibration_forms"] == len(set(cal) & set(s["ids"]))
            and s["other_forms"] == k - s["calibration_forms"],
            "Бюджет слота",
        )
        expect = [
            {
                "replay_pct": r,
                "form_min": m,
                "total_ms": 120000 + 60000 * k * m + ms * (100 + r) // 100,
            }
            for r in (0, 20, 50)
            for m in (1, 2, 3)
        ]
        insist(s["sensitivity"] == expect, "Сценарии слота")
    insist(
        sum(s["audio_ms"] for s in slots) == plan["team_audio_ms"] == a["audio_ms"] * 2
        and max(s["central_ms"] for s in slots) == plan["central_max_ms"]
        and sum(s["central_ms"] for s in slots) == plan["central_total_ms"],
        "Общий расчёт",
    )


def verify(raw):
    files = contents(raw)

    def get(name):
        return parse(files["data/" + name + ".json"])

    registry = get("registry")
    ctrl = get("controls")
    catalog = get("catalogue")
    idx = {r["code"]: r for r in registry}
    insist(
        len(registry) == len(idx) == 47
        and list(idx) == [f"T{i:02}" for i in range(47)]
        and len({x["group"] for x in registry}) == 42
        and len({x["id"] for x in registry + ctrl}) == 53
        and [x["code"] for x in ctrl] == [f"T{i:02}" for i in range(47, 53)]
        and [x["layer"] for x in ctrl] == ["context"] + ["tech"] * 5
        and ctrl[0]["group"] == idx["T29"]["group"],
        "Связи SH, C0, IB",
    )
    insist(
        not any(r["allowed_expert"] or r["allowed_training"] for r in registry + ctrl)
        and not any(get("counts").values()),
        "Непредусмотренный выпуск",
    )
    pcm = get("v1_pcm")
    for r in registry:
        t = r["code"]
        ns = r["duration_ms"]
        ev = pcm[t]
        insist(
            r["version"] == VERSION
            and r["technical_qc"] == "pending"
            and ev["samples"] == ns * 16
            and ev["wav_sha256"] == r["wav_sha256"]
            and ev["outside_diff"] == ev["nonzero_inside"] == 0,
            "Версия или сигнал",
        )
        masks = [m["span"] for m in r["masks"]]
        insist(
            all(0 <= a < b <= ns for a, b in masks)
            and all(x[1] < y[0] for x, y in itertools.pairwise(masks))
            and sum(b - a for a, b in masks) == r["muted_ms"] == ev["hidden"] // 16,
            "Маски",
        )
        insist(
            r["episode_order"][r["order"] - 1] == t
            and len(r["obs"]) == 9
            and set(r["obs"]) <= set(STATE)
            and "".join(x["state"] for x in r["support"]) == r["obs"],
            "Опоры",
        )
    obs = get("observable")
    core = [x for x in registry if x["layer"] != "reserve"]
    groups = {
        key: [x for x in core if x["level"] == level]
        for key, level in (
            ("contact", "contact"),
            ("aspects", "part"),
            ("service", "service"),
        )
    }
    for key, n, expected in [
        ("contact", 20, 118),
        ("aspects", 16, 61),
        ("service", 2, 0),
    ]:
        rows = groups[key]
        insist(
            len(rows) == n and sum(r["obs"][:8].count("E") for r in rows) == expected,
            "Состав SH",
        )
        for i, k in enumerate(FIELDS):
            for state in STATE:
                insist(
                    obs[key]["fields"][k][state]
                    == sum(r["obs"][i] == state for r in rows),
                    "Матрица",
                )
    insist(
        all(x["obs"] == "X" * 9 for x in groups["service"])
        and sum(x["duration_ms"] for x in core) == 3721040
        and sum(x["duration_ms"] for x in registry) == 4207810
        and sum(x["muted_ms"] for x in registry) == 981060,
        "Суммы",
    )
    insist(
        len(catalog) == len({x["id"] for x in catalog}) == 29
        and len({x["project"] for x in catalog}) == 27
        and sum(x["duration_s"] for x in catalog) == 1990
        and all(
            x["stage"] == "metadata_only"
            and not x["audio_received"]
            and not x["eligible"]
            and x["observable"] is None
            for x in catalog
        ),
        "ЦЗ",
    )
    scenarios = get("plans")
    insist(len(scenarios) == 19, "Пропущенные варианты")
    for plan in scenarios.values():
        check_schedule(plan, idx)
    for k in TYPES:
        insist(
            parse(files[f"method/{k}.empty.json"])
            == {"kind": k, "schema_version": "S2-blind-comparison-1", "rows": []},
            "Непустое хранилище",
        )
    metadata = get("files")
    inv = files["evidence/evidence.json"]
    insist(sha(inv) == metadata["pins"]["evidence"], "Журнал")
    for name, h in parse(inv).items():
        insist(sha(files["evidence/" + name]) == h, "Журнал " + name)
    for x in ("interpretation", "owner_focus"):
        insist(
            sha(files[f"evidence/{x}.json"])
            == metadata["judgements" if x == "interpretation" else "owner_questions"],
            "Аннотации",
        )
    proof = get("listening")
    insist(
        len(proof["receipts"]) == 65
        and len(proof["notes"]) == 20
        and all(
            x["copy_nonzero"] == 0 if x["inside"] else x["identical"]
            for group in proof["measurements"].values()
            for x in group
        ),
        "Новые сверки",
    )
    insist(files[PDF].startswith(b"%PDF-"), "Нет PDF")
    with zipfile.ZipFile(io.BytesIO(files[BOOK])) as z:
        insist(
            z.testzip() is None
            and not any(
                "externalLinks/" in n or n.endswith(".bin") for n in z.namelist()
            ),
            "Книга",
        )
    return {
        "files": len(files) + 1,
        "sh": len(registry),
        "controls": len(ctrl),
        "metadata": len(catalog),
        "plans": len(scenarios),
        "accepted_cz": 0,
        "forms": 0,
        "sha256": sha(raw),
    }


def compare_owner_pair(raw, pair):
    """Файлы владельца только читаются. Не устанавливает прав или статусов."""
    import wave

    files = contents(raw)
    pins = parse(files["data/files.json"])["pins"]
    insist(
        sha(pair)
        == pins["pair"]
        == "b74cce8ba834f1464714bec6fe31b630b038afdb9e682a0c1a2dfb55d7a91cec",
        "Другая версия Owner-T00-T01.zip",
    )
    registry = {r["code"]: r for r in parse(files["data/registry.json"])}
    measured = parse(files["data/listening.json"])["measurements"]
    confirmed = {}
    with zipfile.ZipFile(io.BytesIO(pair)) as z:
        masks = parse(z.read("MASKS.json"))
        insist(
            masks["version"] == VERSION
            and masks["dl_full_1_lock"] == pins["dl-full-1"],
            "Версия пары",
        )
        for t in ("T00", "T01"):
            row = registry[t]
            wav = z.read(t + ".wav")
            bounds = masks["records"][t]["masks_ms"]
            insist(
                sha(wav) == row["wav_sha256"]
                and bounds == [x["span"] for x in row["masks"]],
                "Контроль WAV",
            )
            with wave.open(io.BytesIO(wav)) as src:
                insist(
                    src.getparams()[:3] == (1, 2, 16000)
                    and src.getcomptype() == "NONE"
                    and src.getnframes() == row["duration_ms"] * 16,
                    "Шкала WAV",
                )
                pcm = src.readframes(src.getnframes())
            insist(
                len(pcm) == row["duration_ms"] * 32
                and all(not any(pcm[a * 32 : b * 32]) for a, b in bounds),
                "Нарушена маска",
            )
            for x in measured[t]:
                a, b = x["span"]
                insist(
                    sha(pcm[32 * a : 32 * b]) == x["copy_pcm"],
                    "Новая версия контрольного фрагмента",
                )
            confirmed[t] = {
                "duration_ms": row["duration_ms"],
                "masks": len(bounds),
                "matched_windows": len(measured[t]),
                "sha256": sha(wav),
            }
    return confirmed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=Path(ARCHIVE))
    parser.add_argument(
        "--pair", type=Path, help="Необязательно, прежний Owner-T00-T01.zip"
    )
    args = parser.parse_args()
    raw = args.archive.read_bytes()
    result = verify(raw)
    if args.pair:
        result["owner_pair"] = compare_owner_pair(raw, args.pair.read_bytes())
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        )
    )
