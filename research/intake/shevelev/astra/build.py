"""Сборка частной офлайн-очереди из зафиксированного прохода и прежнего S2-data."""

import json
import random
import re
import subprocess
import sys
import tempfile
import zipfile
from base64 import b64encode
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent / "editor"))
import server
from intake import load_batch, require, sha

WORK = ROOT / "private/S2-audio-astra"
BATCH = ROOT / "data/raw/shevelev/733becf48a94cd75661a1073"
LOCK = "bc438485445c40b7295d24f7a6ef2792946d088ce51f107cc7372e67a052241a"
SEED = 20261212
VERSION = "astra-blind-1"
IDS = [
    "w59VrNk4Ib0-07",
    "w59VrNk4Ib0-10",
    "q707tQ-9olk-06-first",
    "k2DxtJaeC8o-02",
    "YtlJucxMyns-03",
    "FMO_1GZ8w3Q-2b",
]
# Наблюдения первого прохода. Поиск фрагмента внутри исходной монтажной части.
CUES = {
    IDS[0]: [
        (39070, "Тихая речь"),
        (60300, "Провал звука"),
        (73000, "Тихая речь"),
        (107900, "Голоса вместе"),
        (138900, "Маскирование"),
        (146500, "Маскирование"),
    ],
    IDS[1]: [
        (25900, "Голоса вместе"),
        (34100, "Тихий ответ"),
        (39900, "Голоса вместе"),
    ],
    IDS[2]: [(50, "Начало обрезано"), (11600, "Провал звука"), (17780, "Обрыв ответа")],
    IDS[3]: [(5000, "До склейки"), (5500, "После склейки")],
    IDS[4]: [
        (9900, "Перевод звонка"),
        (17000, "Смена голоса"),
        (48800, "Голоса вместе"),
    ],
    IDS[5]: [
        (3400, "Провал звука"),
        (110300, "Комментарий поверх речи"),
        (169100, "Голоса вместе"),
        (189300, "Неясная сумма"),
        (255900, "Проверить сумму"),
        (264100, "Проверить сумму"),
    ],
}


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def token_index(rows):
    result = []
    for i, row in enumerate(rows):
        for m in re.finditer(r"[а-яёa-z0-9]+|\[[^\]]+\]", row["text"], re.IGNORECASE):
            if not m[0].startswith("["):
                result.append((i, m[0].lower().replace("ё", "е"), m.start(), m.end()))
    return result


def compare(old, new):
    """Сопоставление на всей непрерывной части без искусственного деления слов на границе окна."""
    indexes = [token_index(s) for s in (old, new)]
    matcher = SequenceMatcher(
        None, *[[t[1] for t in items] for items in indexes], autojunk=False
    )
    marks = [[[] for _ in rows] for rows in (old, new)]
    for op, a, b, x, y in matcher.get_opcodes():
        if op == "equal":
            continue
        for side, lo, hi in ((0, a, b), (1, x, y)):
            for idx, _, start, end in indexes[side][lo:hi]:
                marks[side][idx].append([start, end])
    return marks


def build_call(cid, row, edits, locked, accepted):
    blind = WORK / "blind" / (cid + ".json")
    require(sha(blind) == locked[blind.name], "Изменён независимый проход")
    independent = json.loads(blind.read_bytes())
    path = BATCH / row["path"]
    source, draft = server.load_source(BATCH, sha(BATCH / "receipt.json"), row, edits)
    require(
        source["analysis_sha256"] == accepted[cid]
        and independent["call_id"] == cid
        and independent["version"] == VERSION
        and sha(path) == row["sha256"] == independent["source_sha256"],
        "Проверьте исходники",
    )
    queue = []
    signs = []
    pos = 0
    for p, d, n in zip(source["parts"], draft, independent["parts"], strict=True):
        require(
            all(p[k] == n[k] for k in ("number", "start", "end")),
            "Монтажная карта изменилась",
        )
        turns = n["turns"]
        d["turns"] = [
            {k: t[k] for k in ("start", "end", "text", "role", "flags")} for t in turns
        ]
        old = p["asr"]
        old_marks, new_marks = compare(old, turns)
        signs.append(
            [
                {"speaker": t["speaker"], "noise": t["noise"], "diff": marks}
                for t, marks in zip(turns, new_marks, strict=True)
            ]
        )
        for w, marks in zip(old, old_marks, strict=True):
            a, b = w["start"], w["end"]
            indexes = [
                i for i, t in enumerate(turns) if t["start"] < b and a < t["end"]
            ]
            hits = [(ms, label) for ms, label in CUES[cid] if a <= ms < b]
            for i in indexes:
                t = turns[i]
                if "unclear" in t["flags"] and a <= t["start"] < b:
                    hits.append((t["start"], "Неясная речь"))
            # Доля несопоставленных слов старого текста только для отбора на слух.
            count = len(token_index([w]))
            if count and len(marks) / count >= 0.45:
                hits.append((a, "Текст расходится"))
            labels = list(dict.fromkeys(l for _, l in hits))
            candidates = [t for t in turns if a <= t["start"] < b]
            hints = []
            if any("overlap" in t["flags"] for t in candidates):
                hints.append("Возможное наложение")
            if len({t["speaker"] for t in candidates if t["speaker"] != "U"}) > 1:
                hints.append("Смена голоса")

            def k(mode, p=p, a=a, b=b):
                return len(
                    {
                        c["cluster"]
                        for c in p["clusters"][mode]
                        if c["start"] < b and a < c["end"]
                    }
                )

            queue.append(
                dict(
                    **w,
                    diff=marks,
                    part=p["number"] - 1,
                    number=pos,
                    rows=indexes,
                    labels=labels,
                    cues=hits,
                    hints=hints,
                    focus=hits[0][0] if hits else a,
                    kind="priority" if hits else "other",
                    auto=k("auto"),
                    two=k("two"),
                )
            )
            pos += 1
    server.validate(draft, source)
    eligible = [q for q in queue if q["kind"] == "other"]
    rng = random.Random(str(SEED) + ":" + cid)
    for w in rng.sample(
        eligible, min(len(eligible), max(1, round(len(eligible) * 0.20)))
    ):
        w["kind"] = "sample"
    qc = server.make_export(
        source, {"revision": 0, "saved": None, "parts": draft, "events": []}
    )
    server.validate_export(qc, source)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        mono = Path(tmp) / "listen.flac"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-map_metadata",
                "-1",
                "-ac",
                "1",
                "-ar",
                "16000",
                str(mono),
            ],
            check=True,
        )
        sound = mono.read_bytes()
    segment_ranges = [[s["start"], s["end"]] for s in source["parts"]]
    return {
        "qc": qc,
        "blind_sha256": sha(blind),
        "signs": signs,
        "queue": queue,
        "bounds": segment_ranges,
        "audio": b64encode(sound).decode(),
    }


def main():
    hashes = WORK / "blind.sha256.json"
    require(sha(hashes) == LOCK, "Проверьте контрольную сумму независимого прохода")
    locked = json.loads(hashes.read_bytes())
    receipt, rows, edits = load_batch(BATCH)
    require(set(IDS) <= set(receipt["checked_ids"]), "Неполная партия")
    accepted = {
        r["call_id"]: r["analysis_sha256"]
        for r in json.loads(
            (ROOT / "research/data/shevelev_signal_summary.json").read_bytes()
        )
    }
    calls = [build_call(cid, rows[cid], edits[cid], locked, accepted) for cid in IDS]
    dest = WORK / "delivery"
    dest.mkdir(mode=0o700, exist_ok=True)
    data = {
        "version": VERSION,
        "lock": LOCK,
        "calls": calls,
        "seed": SEED,
        "provenance": {
            "date": "2026-12-12",
            "method": "session_native_audio",
            "input": "FLAC to mono PCM16 16000 Hz WAV",
            "requested_model": "GPT-6.3 Astra",
            "verified_exact_model_id": None,
            "note": "Название в source обозначает запрошенный вариант. Точная сборка модели независимо не подтверждена.",
            "timestamps": "approximate_ms",
            "human_reference": False,
        },
    }
    parts = [("/*CSS*/", "queue.css"), ("/*JS*/", "queue.js")]
    html = (HERE / "queue.html").read_text()
    for token, name in parts:
        html = html.replace(token, (HERE / name).read_text())
    html = html.replace("/*DATA*/", encode(data).replace("<", "\\u003c"))
    (dest / "DialogLab-Astra.html").write_text(html, encoding="utf-8")
    overview = {}
    for c in calls:
        counts = Counter(w["kind"] for w in c["queue"])
        cid = c["qc"]["call_id"]
        overview[cid] = dict(
            windows=len(c["queue"]),
            turns=sum(map(len, c["signs"])),
            **counts,
            unclear=sum(
                "unclear" in t["flags"] for p in c["qc"]["parts"] for t in p["turns"]
            ),
            old_unmatched=sum(bool(w["diff"]) for w in c["queue"]),
            difference_windows=sum(
                bool(w["diff"])
                or any(c["signs"][w["part"]][j]["diff"] for j in w["rows"])
                for w in c["queue"]
            ),
        )
    (WORK / "comparison.json").write_text(
        encode([{k: v for k, v in c.items() if k != "audio"} for c in calls])
    )
    data["calls"] = [
        {k: v for k, v in c.items() if k not in ("audio", "queue")} for c in calls
    ]
    with zipfile.ZipFile(
        dest / "DialogLab-Astra-QC.zip", "w", zipfile.ZIP_DEFLATED
    ) as z:

        def put(name, content):
            entry = zipfile.ZipInfo(name, (2026, 12, 12, 0, 0, 0))
            z.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED)

        put("Astra/pilot.json", encode(data))
        put("Astra/blind.sha256.json", hashes.read_bytes())
        for name in ("open_qc.py", "README_RU.md"):
            put("Astra/" + name, (HERE / name).read_bytes())
        put("Astra.bat", (HERE / "Astra.bat").read_text().replace("\n", "\r\n"))
        for cid in IDS:
            put(
                "Astra/blind/" + cid + ".json",
                (WORK / "blind" / (cid + ".json")).read_bytes(),
            )
    # Единая закрытая доставка, если клиент открывает HTML как исходный код.
    with zipfile.ZipFile(dest / "DialogLab-Astra-Offline.zip", "w") as archive:
        for path in (
            dest / "DialogLab-Astra.html",
            dest / "DialogLab-Astra-QC.zip",
            HERE / "README_RU.md",
        ):
            archive.writestr(
                zipfile.ZipInfo(path.name, (2026, 12, 12, 0, 0, 0)),
                path.read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
            )
    print(json.dumps(overview, indent=2))
    for f in dest.iterdir():
        print(f.name, f.stat().st_size, sha(f))


if __name__ == "__main__":
    main()
