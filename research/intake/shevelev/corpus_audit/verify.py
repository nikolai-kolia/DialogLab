"""Сверка неизменяемых источников, предъявленных WAV и закрытых записей сессии.

В журнале хранится только описание поданного интервала. Оно не подтверждает
воспроизведение на устройстве человека. Сверяем PCM, а не доверяем отметке.
"""

import csv
import hashlib
import io
import json
import re
import subprocess
import wave
from datetime import datetime
from pathlib import Path

from .core import contained, merge, require, valid

ROOT = Path(__file__).resolve().parents[4]
AREA = ROOT / "private/S2-corpus-audit"
IN = ROOT / "private/S2-audio-full/input"
PREV = ROOT / "private/S2-owner-review/results"
EDGE = ROOT / "private/S2-edges/audit"
DATA = ROOT / "research/data"
BATCH = ROOT / "data/raw/shevelev/733becf48a94cd75661a1073"
LOCK = "425910d32454e8c31eca203fac7b2e768a14010edbce3ec07d644099e44edc44"
EVIDENCE_SHA = "1b9356fb740f4b8f350276e20d01418141e381b1e83aa94962419adf17057a93"
EDGE_SET = "5a4a38cd36cdb27d3a2a0a9c9066ed3351c397e61b77e336ccd28f0db21d0abc"
PINS = {
    "research/data/source_registry.csv": "ad861d65ff75a4998b51408585646bf507bf307ef6f2760faf65d644ad0f5f7d",
    "private/S2-owner-review/results/inputs/exposure.csv": "88317d88220eb663a195c5a34abc8c7284274bde1eec0ae99cca8275f2682476",
    "research/data/corpus_index.json": "fbcc5377007ca4bd978c43b2b900316619d0db9d5f1cb9690208dac87a36c6f1",
    "research/data/shevelev_manifest.json": "996ff8b4082727d53a40a60caad77484161a6e2a49afaa28024ddcf8da48b0db",
    "research/data/data_manifest.json": "683ea184bd8bb60d8de815edbcbbcd6dc625fe0a94928506b2e06a88346527d2",
    "research/intake/shevelev/full/batches.csv": "35a2f3614839e49677ea4904dc41f6b9d474c5baeaf46cdf33d5221ec20c561d",
    "research/annotation/rubric.md": "b784a3fe72f363b1ab5604811c8002e5c5950a6cd8f7b99235a6278c1ef2b5fc",
    "research/annotation/label_manifest.json": "b1c187de62ff2451c004955b2e7ac2c3565c2311652c532af680d493d8e5a8e5",
    "research/features/pilot_roles.json": "a40fdafb21889017dae76a58404dcbce2f392cf711e03a85bde219e36d04d650",
    "private/S2-owner-review/results/summary/records.json": "f822cd33e1a3e7feb8c8adc7f689438947e41743a93af88e3e9a7f4a135107c0",
    "private/S2-audio-full/delivery/425910d32454/Full/machine.json": "a6761430a409a96e7c664596a9116dd96bbf9c881a4cda4c4928a7609ecf0546",
    "private/S2-edges/audit/timing.json": "d5397961f652ad23eee1fe9cc704b7b4fa4aedf20e7ac1d40ebd55ae695c023d",
    "private/S2-edges/audit/risk.json": "cc37eb1fbe6188da1e6ca2b24a6f3def3285e28db821986d8a3570d5e1cb6c9f",
    "private/S2-owner-review/dependencies/graph.json": "0958638bf24856dde99c2eab3a6a5f0354372ce7a752bca9ed188ea6a34b6f9a",
}


def read(path):
    return json.loads(path.read_bytes())


def encode(x):
    return (
        json.dumps(x, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        + "\n"
    ).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(path, want):
    require(
        not path.is_symlink() and path.is_file() and checksum(path) == want,
        "Не совпала версия "
        + (str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name),
    )


def verify_bases():
    for name, h in PINS.items():
        checked(ROOT / name, h)
    paths = sorted(EDGE.glob("T[0-9][0-9].json"))
    require(
        len(paths) == 47 and not any(p.is_symlink() for p in paths),
        "Неполный контроль краёв",
    )
    require(
        digest("".join(f"{checksum(p)}  {p.name}\n" for p in paths).encode())
        == EDGE_SET,
        "Карта краёв изменилась",
    )


def base_records():
    verify_bases()
    label = read(ROOT / "research/annotation/label_manifest.json")
    require(
        label["received_primary_forms"]
        == label["received_independent_ratings"]
        == label["adjudication_records"]
        == 0
        and label["rubric_sha256"] == PINS["research/annotation/rubric.md"],
        "Новая версия меток",
    )
    m = read(IN.parent / "delivery" / LOCK[:12] / "Full/machine.json")
    require(
        m["lock"] == LOCK
        and m["manifest"] == checksum(BATCH / "metadata/manifest.json"),
        "Версия источника",
    )
    sh = {r["call_id"]: r for r in read(DATA / "shevelev_manifest.json")["records"]}
    ib = {
        r["id"]: r for r in read(DATA / "data_manifest.json")["pilot"]["conversations"]
    }
    ids = read(PREV / "summary/records.json")
    old = {r["code"]: r for r in m["records"]}
    with (ROOT / "research/intake/shevelev/full/batches.csv").open() as f:
        queue = list(csv.DictReader(f))
    require(
        set(old) == set(ids) == {f"T{i:02}" for i in range(53)}
        and len(queue) == len(old) == len(m["records"]) == 53,
        "Состав",
    )
    require(
        len(sh) == 48
        and len(ib) == 5
        and set(sh) | set(ib) == {r["id"] for r in old.values()},
        "Каталог",
    )
    for i, item in enumerate(queue):
        code = f"T{i:02d}"
        meta = old[code]
        require(
            meta["id"] == item["call_id"] and meta["batch"] == item["batch"],
            "Переставлены ID",
        )
        checked(PREV / code / "done.json", ids[code])
        done = read(PREV / code / "done.json")
        for name, expected in done.items():
            require(Path(name).name == name, "Путь в квитанции")
            checked(PREV / code / name, expected)
        o = read(PREV / code / "audit.json")
        require(
            o["lock"] == LOCK
            and o["code"] == code
            and o["id"] == meta["id"]
            and o["group"] == meta["group"]
            and o["qc"] == "pending"
            and o["admitted"] is False,
            "Статус изменён",
        )
        if meta["kind"] == "calls":
            require(
                {"record.json", "candidate.wav"} <= done.keys(), "Нет копии " + code
            )
            rec = read(PREV / code / "record.json")
            require(
                rec["version"] == "owner-derived-1"
                and rec["parent"] == LOCK
                and rec["released"] is False
                and rec["confirmations"] == []
                and rec["status"] == "pending",
                "Не исходный черновик",
            )
            for k in ("code", "bounds", "id", "group", "sha", "oldsha", "excluded"):
                require(rec[k] == meta[k], "Несоответствие базовой версии")
        else:
            rec = None
        yield meta, sh.get(meta["id"]) or ib[meta["id"]], rec


def pcm(data):
    with wave.open(io.BytesIO(data)) as w:
        require(
            w.getparams()[:3] == (1, 2, 16000) and w.getcomptype() == "NONE",
            "Формат WAV",
        )
        buf = w.readframes(w.getnframes())
        require(
            len(buf) == w.getnframes() * 2 and len(data) == 44 + len(buf),
            "Заголовок или обрыв WAV",
        )
        return buf


def decode_origin(path, meta):
    # Повторить нормализацию по исходным кадрам, без склейки на входе ресемплера.
    raw = bytearray()
    for lo, hi in meta["frames"]:
        raw.extend(
            subprocess.check_output(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(path),
                    "-af",
                    f"atrim=start_sample={lo}:end_sample={hi},aresample=16000",
                    "-ac",
                    "1",
                    "-f",
                    "s16le",
                    "-",
                ]
            )
        )
        n = round(hi * 16000 / meta["hz"])
        require(abs(len(raw) // 2 - n) <= 1, "Длительность части")
        del raw[2 * n :]
    return raw


def compare_pcm(copy, src, spans):
    require(
        len(copy) == len(src) and len(copy) > 0 and len(copy) % 32 == 0,
        "Длительность копии",
    )
    require(spans == merge(spans), "Порядок масок")
    pos = 0
    for span in spans:
        require(valid(span, len(copy) // 32), "Выход за край аудио")
        a, b = (x * 32 for x in span)
        require(not any(copy[a:b]), "Сигнал под маской")
        require(copy[pos:a] == src[pos:a], "Различие вне масок")
        pos = b
    require(copy[pos:] == src[pos:], "Различие в хвосте")


def audio(meta, catalog, rec, decode):
    code = meta["code"]
    blobs = {}
    for n, expected in enumerate(meta["listen"]):
        path = IN / code / f"{n}.wav"
        checked(path, expected)
        raw = pcm(path.read_bytes())
        if meta["kind"] == "calibration":
            channel = catalog["audio"][n]
            checked(ROOT / channel["path"], channel["sha256"])
            require(
                expected == channel["sha256"]
                and digest(raw) == meta["pcm"][n]
                and len(raw) // 2 == round(catalog["duration_s"] * 16000),
                "Неверный канал IB",
            )
            blobs[str(n)] = (expected, raw)
        else:
            path = (
                BATCH
                / (meta["kind"] if meta["kind"] == "calls" else "context")
                / (meta["id"] + ".flac")
            )
            checked(path, catalog["sha256"])
            require(
                catalog["case_group"] == meta["group"]
                and catalog["kind"] == meta["kind"]
                and meta["sha"] == [catalog["sha256"]]
                and len(raw) == meta["bounds"][-1][1] * 32
                and digest(raw) == meta["media"]["pcm16_sha256"],
                "Источник " + code,
            )
            if decode:
                require(decode_origin(path, meta) == raw, "Декодирование " + code)
            blobs["source"] = (expected, raw)
    if rec is not None:
        path = PREV / code / "candidate.wav"
        checked(path, rec["wav_sha256"])
        copy = pcm(path.read_bytes())
        require(digest(blobs["source"][1]) == rec["input_pcm_sha256"], "Шкала " + code)
        compare_pcm(copy, blobs["source"][1], rec["masks"])
        blobs["copy"] = (rec["wav_sha256"], copy)
    elif meta["kind"] == "calibration":
        require(
            len(blobs) == 2
            and blobs["0"][0] != blobs["1"][0]
            and len(blobs["0"][1]) == len(blobs["1"][1]),
            "Пара IB",
        )
        checked(ROOT / catalog["asr_path"], catalog["asr_sha256"])
    return blobs


def verify_ranges(code, lines, blobs):
    coverage = {}
    for row in lines:
        label = row["source"]
        require(row["code"] == code and label in blobs, "Подмена источника " + code)
        sha, signal = blobs[label]
        duration = round(len(signal) / 32)
        require(
            row["sha256"] == sha
            and row["length"] == duration
            and valid(row["span"], duration),
            "Хеш или время предъявления " + code,
        )
        a, b = row["span"]
        block = signal[a * 32 : b * 32]
        require(
            row["pcm"] == digest(block)
            and row["bytes"] == 44 + len(block)
            and datetime.fromisoformat(row["utc"]).tzinfo is not None,
            "Квитанция PCM " + code,
        )
        coverage.setdefault(label, []).append([a, b])
    return {k: merge(v) for k, v in coverage.items()}


def verify_coverage(ranges, end, masks):
    blocks = ranges.get("source", [])
    require(ranges.get("copy") == [[0, end]], "Копия прослушана не полностью")
    for span in masks:
        require(contained(span, blocks), "Пробел в сверке масок")


def listen_log(meta, blobs, masks):
    code = meta["code"]

    def rows(p):
        return [json.loads(v) for v in p.read_bytes().splitlines()]

    path = AREA / "receipts" / (code + ".jsonl")
    raw = rows(path)
    coverage = verify_ranges(code, raw, blobs)
    extra = AREA / "checks" / path.name
    repeat = rows(extra) if extra.exists() else []
    repeat_ranges = verify_ranges(code, repeat, blobs)
    if meta["kind"] == "calls":
        verify_coverage(coverage, meta["bounds"][-1][-1], masks)
        for span in masks:
            require(
                any(
                    row["source"] == "source" and contained(span, [row["span"]])
                    for row in repeat
                ),
                "Нет отдельной повторной сверки " + code,
            )
    elif meta["kind"] == "context":
        require(coverage["source"] == [[0, meta["bounds"][-1][-1]]], "Контекст")
    else:
        require(coverage["0"] == coverage["1"] and coverage["0"], "Контроль каналов")
    return {
        "receipt": checksum(path),
        "spans": coverage,
        "passes": len(raw),
        "additional": repeat_ranges,
        "additional_passes": len(repeat),
    }


def observations(code, review, proof):
    item = read(AREA / "notes" / (code + ".json"))
    require(
        item["code"] == code and item["receipt_sha256"] == proof["receipt"],
        "Связь с заметкой " + code,
    )
    forms = [k for k, v in review["forms"].items() if int(code[1:]) in v]
    require(len(forms) == 1, "Нет ситуации " + code)
    update = review["revisions"].get(code, {})
    require(
        set(update)
        <= {"heard", "loss", "obs", "shape", "evidence", "proposal", "risk", "basis"}
        and (not update or update.get("basis")),
        "Изменение без причины " + code,
    )
    return {
        **item,
        **update,
        "form": forms[0],
        "role_in_copy": review["role_exception"].get(code, "clear"),
    }


def input_inventory():
    paths = sorted(
        p
        for folder in ("receipts", "notes", "checks")
        for p in (AREA / folder).iterdir()
        if p.suffix in (".json", ".jsonl", ".http")
    )
    result = {p.relative_to(AREA).as_posix(): checksum(p) for p in paths}
    require(
        all(not p.is_symlink() and p.is_file() for p in paths),
        "Ссылка в материалах аудита",
    )
    return result


def freeze():
    """Однократная запись описи, без перезаписи или автоматического одобрения."""
    path = AREA / "evidence.sha256.json"
    with path.open("xb") as f:
        f.write(encode(input_inventory()))
    return checksum(path)


def verify_inventory(pin):
    require(re.fullmatch("[0-9a-f]{64}", pin), "Не указан хеш описи")
    checked(AREA / "evidence.sha256.json", pin)
    require(
        input_inventory() == read(AREA / "evidence.sha256.json"),
        "Изменены входы аудита",
    )
