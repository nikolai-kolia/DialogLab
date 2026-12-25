"""Закладки и хронометраж одного эксперта. Не часть S2-review-1.1."""

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import io
import json
import zipfile

from .store import audit, check, encoded

COUNTERS = (
    "initial_ms",
    "replay_ms",
    "form_ms",
    "other_active_ms",
    "break_ms",
    "briefing_ms",
)
FAULTS = {
    "late",
    "speed",
    "mute",
    "clock",
    "seek",
    "interrupted",
    "media",
    "suspend",
    "disabled",
    "coverage_limit",
    "technical",
}
SECTIONS = {*(f"K{i}" for i in range(1, 9)), "outcome"}
MAX_UTC_MS = 253402300799999


def utc(ms):
    dt = datetime.fromtimestamp(ms // 1000, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + f".{ms % 1000:03d}Z"


def integer(v, cap):
    return type(v) is int and 0 <= v <= cap


def item(raw, keys):
    return isinstance(raw, dict) and set(raw) == set(keys)


def spans(raw, limit, maximum):
    check(isinstance(raw, list) and len(raw) <= limit, "Слишком много интервалов")
    for p in raw:
        check(
            isinstance(p, list)
            and len(p) == 2
            and all(integer(x, maximum) for x in p)
            and p[0] < p[1],
            "Границы закладки выходят за пределы WAV",
        )


def validate_timing(t, duration):
    check(
        item(
            t,
            (
                *COUNTERS,
                "started_ms",
                "stopped_ms",
                "paused",
                "briefing",
                "faults",
                "played",
            ),
        ),
        "Неверная структура замера",
    )
    check(
        all(integer(t[k], MAX_UTC_MS) for k in (*COUNTERS, "started_ms", "stopped_ms"))
        and t["started_ms"] >= 946684800000
        and t["stopped_ms"] - t["started_ms"] == sum(t[k] for k in COUNTERS)
        and type(t["paused"]) is bool
        and type(t["briefing"]) is bool,
        "Интервалы времени не согласованы",
    )
    notes = t["faults"]
    check(
        isinstance(notes, list)
        and all(type(v) is str and v in FAULTS for v in notes)
        and len(set(notes)) == len(notes),
        "Неизвестный тип сбоя",
    )
    spans(t["played"], 256, duration)
    check(
        all(l[1] < r[0] for l, r in zip(t["played"], t["played"][1:])),
        "Перекрытие учтённых отрезков",
    )


def validate(obj, duration, previous=None):
    check(
        item(obj, ("position_ms", "marks", "selected", "section", "timing"))
        and integer(obj["position_ms"], duration)
        and type(obj["section"]) is str
        and obj["section"] in SECTIONS,
        "Проверьте позицию и раздел",
    )
    spans(obj["marks"], 32, duration)
    idx = obj["selected"]
    check(idx is None or integer(idx, len(obj["marks"]) - 1), "Выберите свою закладку")
    t = obj["timing"]
    if t is not None:
        validate_timing(t, duration)
    earlier = previous and previous["timing"]
    if earlier:
        check(
            t is not None
            and earlier["started_ms"] == t["started_ms"]
            and all(t[k] >= earlier[k] for k in COUNTERS)
            and set(earlier["faults"]) <= set(t["faults"])
            and all(
                any(a <= x < y <= b for a, b in t["played"])
                for x, y in earlier["played"]
            ),
            "Потеря измерений. Проверьте актуальность черновика.",
            409,
        )
    return obj


def get(db, alias, expert):
    row = db.execute(
        "SELECT payload FROM workspaces WHERE call=? AND expert=?", (alias, expert)
    ).fetchone()
    return json.loads(row[0]) if row else None


def put(db, alias, expert, payload, duration_ms, final):
    previous = get(db, alias, expert)
    if "workspace" not in payload:
        if not (previous and previous["timing"] and final):
            return
        obj = previous
        if "disabled" not in obj["timing"]["faults"]:
            obj["timing"]["faults"].append("disabled")
    else:
        obj = validate(payload["workspace"], duration_ms, previous)
    db.execute(
        """INSERT INTO workspaces(call,expert,payload) VALUES(?,?,?)
                ON CONFLICT(call,expert) DO UPDATE SET payload=excluded.payload""",
        (alias, expert, encoded(obj)),
    )


def timing_row(slot, alias, t, ms, final, extra):
    problems = set(t["faults"]) | set(extra)
    if not final:
        problems.add("incomplete")
    if t["briefing"]:
        problems.add("unfinished_briefing")
    if t["paused"]:
        problems.add("paused_at_end")
    if t["played"] != [[0, ms]]:
        problems.add("incomplete_coverage")
    if t["initial_ms"] <= 0 or abs(t["initial_ms"] - ms) > max(350, ms * 0.015):
        problems.add("duration")
    return {
        "slot": slot,
        "input_id": alias,
        "started_at": utc(t["started_ms"]),
        "stopped_at": utc(t["stopped_ms"]),
        **{name: t[name] for name in COUNTERS},
        "valid_first_pass": not problems,
    }, sorted(problems)


def timing_export(db, actor):
    """Отдельный путь выгрузки до раскрытия панелей. Без оценок, имён файлов, ролей и закладок."""
    technical = bool(db.execute("SELECT fixture FROM instance").fetchone()[0])
    records = list(
        db.execute("""SELECT t.expert,t.call,t.package,t.active,w.payload,f.form IS NOT NULL AS final
        FROM tasks t LEFT JOIN workspaces w ON w.call=t.call AND w.expert=t.expert
        LEFT JOIN primary_forms f ON f.call=t.call AND f.expert=t.expert ORDER BY t.expert,t.call""")
    )
    clocks = {}
    for i, r in enumerate(records):
        if r["payload"]:
            t = json.loads(r["payload"])["timing"]
            if t:
                clocks[i] = t
    flags = defaultdict(set)
    last = {}
    briefs = defaultdict(list)
    for i, t in sorted(clocks.items(), key=lambda x: x[1]["started_ms"]):
        slot = records[i]["expert"]
        if t["briefing_ms"] > 0:
            briefs[slot].append(i)
        if slot in last and t["started_ms"] < clocks[last[slot]]["stopped_ms"]:
            for index in (i, last[slot]):
                flags[index].add("concurrent")
        if slot not in last or clocks[last[slot]]["stopped_ms"] < t["stopped_ms"]:
            last[slot] = i
    for indices in briefs.values():
        if len(indices) > 1:
            for i in indices:
                flags[i].add("repeated_briefing")
    rows = []
    status = []
    for i, r in enumerate(records):
        pkg = json.loads(r["package"])
        ms = round(pkg["calls"][0]["duration"] * 1000)
        faults = ["no_clock"]
        if i in clocks:
            t = clocks[i]
            validate_timing(t, ms)
            row, faults = timing_row(
                r["expert"], r["call"], t, ms, r["final"], flags[i]
            )
            rows.append(row)
        status.append(
            dict(
                slot=r["expert"],
                input_id=r["call"],
                duration_ms=ms,
                submitted=bool(r["final"]),
                active=bool(r["active"]),
                issues=faults,
                assignment_sha256=pkg["assignment_sha256"],
            )
        )

    def document(items):
        return encoded(
            dict(schema_version="S2-blind-comparison-1", kind="timing", rows=items)
        ).encode()

    files = {
        "timing.json": document([] if technical else rows),
        "fixture-timing.json": document(rows if technical else []),
        "status.json": encoded(
            dict(schema="portal-time-1", technical_fixture=technical, records=status)
        ).encode(),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, value in files.items():
            z.writestr(name, value)
        z.writestr(
            "SHA256SUMS.txt",
            "".join(
                hashlib.sha256(v).hexdigest() + "  " + k + "\n"
                for k, v in files.items()
            ),
        )
    audit(db, actor, "export_timing")
    out.seek(0)
    return out
