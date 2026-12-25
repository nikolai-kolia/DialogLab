"""Локальная сверка выдачи и необязательного JSON. Python 3.10+, стандартная библиотека."""

import argparse
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path


def expect(ok, label):
    if not ok:
        raise ValueError(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def unique(pairs):
    values = dict(pairs)
    expect(len(values) == len(pairs), "Повтор поля JSON")
    return values


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def check_export(raw, manifest):
    expect(len(raw) <= 262144, "Неверный размер")
    obj = parse(raw)
    expect(
        set(obj) == {"sha256", "payload"}
        and obj["sha256"] == digest(canonical(obj["payload"])),
        "Целостность JSON",
    )
    data = obj["payload"]
    expect(
        set(data) == {"schema", "manifest", "copies", "entries", "purpose"}
        and data["schema"] == "dialoglab-owner-listen/1"
        and data["purpose"] == "notes_only"
        and data["manifest"] == digest(canonical(manifest))
        and data["copies"] == manifest["copies"],
        "Версия аудио или очереди",
    )
    entries = data["entries"]
    expect(
        type(entries) is dict and entries.keys() <= manifest["cards"].keys(),
        "Посторонняя карточка",
    )
    filled = 0
    for code, entry in entries.items():
        expect(
            set(entry)
            == {"when", "answers", "full", "comment", "code", "version", "wav_sha256"},
            "Поля",
        )
        meta = manifest["copies"][code]
        expect(
            entry["code"] == code
            and entry["version"] == meta["version"]
            and entry["wav_sha256"] == meta["wav"],
            "Подмена версии",
        )
        expect(
            type(entry["full"]) is bool
            and type(entry["comment"]) is str
            and len(entry["comment"].encode("utf-16-le")) <= 2000,
            "Тип ответа",
        )
        expect(
            re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", entry["when"]),
            "Дата",
        )
        datetime.strptime(entry["when"], "%Y-%m-%dT%H:%M:%S.%fZ")
        a = entry["answers"]
        keys = manifest["cards"][code]["questions"]
        expect(type(a) is dict and a.keys() <= set(keys), "Неизвестный вопрос")
        for q, value in a.items():
            expect(value in manifest["questions"][q]["choices"], "Неизвестный вариант")
        if entry["full"] and set(a) == set(keys):
            filled += 1
    return {"entries": len(entries), "complete_notes": filled, "purpose": "notes_only"}


def verify_tree(root):
    for line in (root / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        h, name = line.split("  ", 1)
        p = (root / name).resolve()
        expect(
            p.is_relative_to(root.resolve()) and digest(p.read_bytes()) == h,
            "Сверьте " + name,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("answer", nargs="?", type=Path)
    opt = p.parse_args()
    base = Path(__file__).resolve().parent
    verify_tree(base)
    print("Контрольные суммы комплекта совпали.")
    if opt.answer:
        print(
            check_export(
                opt.answer.read_bytes(), parse((base / "QUEUE.json").read_bytes())
            )
        )
    print("Файлы не изменены. Проверка не создаёт допуск или подтверждение QC.")
