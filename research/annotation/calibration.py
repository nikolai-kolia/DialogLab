"""Оценка бюджета только по разрешённому хронометражу. Бланки не нужны."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile

DEFAULT = Path(__file__).resolve().parents[2] / "reports/stages/S2-pilot-ready.json"
ALLOWED = {"timing.json", "fixture-timing.json", "status.json", "SHA256SUMS.txt"}
MS = {
    "initial_ms",
    "replay_ms",
    "form_ms",
    "other_active_ms",
    "break_ms",
    "briefing_ms",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def timestamps(row):
    stamps = []
    for field in ("started_at", "stopped_at"):
        raw = row[field]
        require(isinstance(raw, str) and raw.endswith("Z"), "Ожидается время UTC")
        stamps.append(datetime.fromisoformat(raw))
    dt = stamps[1] - stamps[0]
    elapsed = (dt.days * 86400 + dt.seconds) * 1000000 + dt.microseconds
    require(
        all(type(row[k]) is int and row[k] >= 0 for k in MS)
        and elapsed == sum(row[k] for k in MS) * 1000,
        "Двойной счёт или разрыв",
    )
    return stamps


def unique_fields(pairs):
    values = dict(pairs)
    require(len(values) == len(pairs), "Повтор поля JSON")
    return values


def timing_only(file):
    with ZipFile(file) as z:
        require(
            len(z.infolist()) == len(ALLOWED)
            and set(z.namelist()) == ALLOWED
            and sum(f.file_size for f in z.infolist()) <= 2**20,
            "Нужна только выгрузка времени калибровки",
        )
        raw = {n: z.read(n) for n in z.namelist()}
    expected = {
        hashlib.sha256(raw[name]).hexdigest() + "  " + name
        for name in ALLOWED - {"SHA256SUMS.txt"}
    }
    require(
        sorted(raw["SHA256SUMS.txt"].decode().splitlines()) == sorted(expected),
        "Нарушена целостность",
    )
    status = json.loads(raw["status.json"], object_pairs_hook=unique_fields)
    require(
        isinstance(status, dict)
        and set(status) == {"schema", "technical_fixture", "records"}
        and status["schema"] == "portal-time-1"
        and isinstance(status["records"], list),
        "Неизвестный состав журнала",
    )
    clock, tech = [
        json.loads(raw[name], object_pairs_hook=unique_fields)
        for name in ("timing.json", "fixture-timing.json")
    ]
    for table in (clock, tech):
        require(
            isinstance(table, dict)
            and set(table) == {"kind", "schema_version", "rows"}
            and table["kind"] == "timing"
            and table["schema_version"] == "S2-blind-comparison-1"
            and isinstance(table["rows"], list),
            "Схема времени",
        )
    require(
        status["technical_fixture"] is False and not tech["rows"],
        "Учебный стенд не измеряет время экспертов",
    )
    return clock["rows"], status["records"]


def parameters(rows, records, expected_ms):
    require(len(rows) == len(records) == 4, "Нужны все четыре первичных замера")

    def key(row):
        pair = (row["slot"], row["input_id"])
        require(
            all(
                isinstance(s, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", s)
                for s in pair
            ),
            "Нужны псевдонимы, а не имена участников",
        )
        return pair

    info = {key(s): s for s in records}
    slots = {r["slot"] for r in rows}
    ids = {r["input_id"] for r in rows}
    require(
        len(slots) == len(ids) == 2
        and len(info) == 4
        and set(info) == {key(r) for r in rows} == {(s, c) for s in slots for c in ids},
        "Два контакта одной пары",
    )
    lengths = {}
    hashes = {}
    for s in records:
        require(
            set(s)
            == {
                "slot",
                "input_id",
                "submitted",
                "active",
                "issues",
                "duration_ms",
                "assignment_sha256",
            }
            and s["submitted"] is True
            and s["active"] is True
            and s["issues"] == []
            and type(s["duration_ms"]) is int
            and s["duration_ms"] > 0
            and re.fullmatch(r"[a-f0-9]{64}", s["assignment_sha256"]),
            "Неполный замер или сбой",
        )
        c = s["input_id"]
        require(
            lengths.setdefault(c, s["duration_ms"]) == s["duration_ms"]
            and hashes.setdefault(c, s["assignment_sha256"]) == s["assignment_sha256"],
            "Несопоставимые версии",
        )
    require(
        sorted(lengths.values()) == sorted(expected_ms)
        and len(set(hashes.values())) == 2,
        "Другие контакты или шкала",
    )
    total = sum(lengths.values())
    per_person = []
    for slot in slots:
        two = sorted(
            (r for r in rows if r["slot"] == slot), key=lambda r: r["started_at"]
        )
        for r in two:
            require(
                set(r)
                == MS
                | {"slot", "input_id", "started_at", "stopped_at", "valid_first_pass"}
                and r["valid_first_pass"] is True
                and abs(r["initial_ms"] - lengths[r["input_id"]])
                <= max(350, 0.015 * lengths[r["input_id"]]),
                "Нет действительного первого прохода",
            )
        require(timestamps(two[0])[1] <= timestamps(two[1])[0], "Перекрытие замеров")
        require(
            two[0]["briefing_ms"] > 0 and two[1]["briefing_ms"] == 0,
            "Нужен один измеренный инструктаж на человека перед первым контактом",
        )
        f = sum(r["form_ms"] + r["other_active_ms"] for r in two) / 2
        ratio = sum(r["replay_ms"] for r in two) / total
        per_person.append(dict(f_ms=f, r=ratio, b_ms=two[0]["briefing_ms"]))
    return {k: max(p[k] for p in per_person) for k in per_person[0]}


def project(plans, params, limit_ms=1800000, backup=False):
    """Проверяем отдельно относительные повторы и один полный повтор самого длинного."""
    p = params
    modes = ["without-T01"] if backup else ["v2-6x6", "v2-6x4"]
    results = {}
    decision = None
    for name in modes:
        plan = plans[name]
        k = plan["forms"] // 6
        overhead = p["b_ms"] + k * p["f_ms"]
        base = overhead + (1 + p["r"]) * plan["max_slot_ms"]
        stress = overhead + plan["stress_max_ms"] - 120000 * (k + 1)
        fits = max(base, stress) <= limit_ms and not (k == 6 and limit_ms <= 1500000)
        results[name] = dict(
            max_ms=round(base),
            max_with_long_repeat_ms=round(stress),
            fits=fits,
            reference_ms=plan["central_max_ms"],
        )
        if fits and not decision:
            decision = name
    return dict(
        parameters=p,
        plans=results,
        limit_ms=limit_ms,
        recommendation_only=decision or "reduce_or_reschedule",
        assignment_created=False,
    )


def evaluate(path, minutes=30, backup=False):
    rows, status = timing_only(path)
    p = parameters(rows, status, [157610, 155570 if backup else 46530])
    plans = json.loads(DEFAULT.read_bytes())["plans"]
    return project(plans, p, minutes * 60000, backup)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive", type=Path)
    ap.add_argument("--limit", type=int, choices=[25, 30], default=30)
    ap.add_argument(
        "--reserve", action="store_true", help="Только для новой калибровки T00 и T12"
    )
    opt = ap.parse_args()
    print(json.dumps(evaluate(opt.archive, opt.limit, opt.reserve), indent=2))
