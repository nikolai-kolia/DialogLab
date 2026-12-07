"""Проверить два первичных бланка по выданным пакетам. Исходные байты сохранить в закрытом ZIP."""

import argparse
import hashlib
import json
import math
import os
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from prepare_review import PRIVATE

TOKEN = (
    "form_version",
    "assignment_sha256",
    "mode",
    "rubric_version",
    "expert",
    "source",
    "manifest_sha256",
    "rubric_sha256",
)
SKILLS = {f"K{i}" for i in range(1, 9)}
RATINGS = {"0", "1", "2", "3", "NA", "ND"}
OUTCOMES = {f"O{i}" for i in range(1, 7)} | {"ND"}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def distinct(pairs):
    row = {}
    for k, v in pairs:
        require(k not in row, "Повтор поля JSON")
        row[k] = v
    return row


def decode(raw):
    require(len(raw) <= 4_000_000, "Слишком большой JSON")
    return json.loads(raw, object_pairs_hook=distinct)


def validate(package, raw):
    data = decode(raw)
    require(
        set(data) == set(TOKEN) | {"status", "exported_at", "records"}, "Поля бланка"
    )
    require(
        data["status"] == "final"
        and package["mode"] == "independent"
        and all(data[k] == package[k] for k in TOKEN),
        "Бланк, эксперт, режим или версия не соответствуют назначению",
    )
    require(
        datetime.fromisoformat(data["exported_at"]).tzinfo is not None,
        "Дата без часового пояса",
    )
    calls = {c["id"]: c for c in package["calls"]}
    require(calls.keys() == data["records"].keys(), "Состав контактов")
    for cid, row in data["records"].items():
        require(
            set(row) == {"role", "skills", "outcome", "deal_evidence"}
            and row["deal_evidence"] == "unavailable",
            "Схема строки, статус CRM",
        )
        require(
            row["role"] in {v for v, _ in package["roles"]}
            and row["skills"].keys() == SKILLS,
            "Роль или состав компетенций",
        )
        for k, it in [*row["skills"].items(), ("outcome", row["outcome"])]:
            require(
                set(it) == {"value", "note", "start", "end"}
                and all(isinstance(v, str) and len(v) <= 1000 for v in it.values()),
                "Схема наблюдения",
            )
            val = it["value"]
            require(
                val in (OUTCOMES if k == "outcome" else RATINGS) and it["note"].strip(),
                "Категория или обоснование",
            )
            if k != "outcome" and row["role"] == "unclear":
                require(val == "ND", "Неопределённая роль требует ND")
            if val not in {"NA", "ND"} or it["start"] or it["end"]:
                a, b = float(it["start"]), float(it["end"])
                require(
                    math.isfinite(a)
                    and math.isfinite(b)
                    and 0 <= a < b <= calls[cid]["duration"],
                    "Границы наблюдения",
                )
    return data


def comparison(packages, forms):
    left, right = [validate(p, r) for p, r in zip(packages, forms, strict=True)]
    require(left["expert"] != right["expert"], "Требуются два разных эксперта")
    require(
        all(left[k] == right[k] for k in TOKEN if k != "expert"),
        "Несовместимые назначения",
    )
    require(
        sorted(packages[0]["calls"], key=lambda c: c["id"])
        == sorted(packages[1]["calls"], key=lambda c: c["id"]),
        "Разные группы, контакты или шкалы времени",
    )
    differences = {}
    for cid, a in left["records"].items():
        b = right["records"][cid]
        diff = [
            k
            for k in sorted(SKILLS)
            if a["skills"][k]["value"] != b["skills"][k]["value"]
        ]
        if a["role"] != b["role"]:
            diff.append("role")
        if a["outcome"]["value"] != b["outcome"]["value"]:
            diff.append("outcome")
        differences[cid] = diff
    return {
        "version": "paired-1",
        "experts": [left["expert"], right["expert"]],
        "form_sha256": [hashlib.sha256(r).hexdigest() for r in forms],
        "assignment_sha256": left["assignment_sha256"],
        "category_disagreements": differences,
        "adjudication": None,
    }


def merge(package_paths, form_paths, output):
    require(
        output.resolve().is_relative_to(PRIVATE.resolve()),
        "Объединённые ответы хранятся в закрытой папке",
    )
    packages = [decode(p.read_bytes()) for p in package_paths]
    forms = [p.read_bytes() for p in form_paths]
    result = comparison(packages, forms)
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=output.parent) as temp:
        with zipfile.ZipFile(temp, "w") as archive:
            for i, raw in enumerate(forms, 1):
                archive.writestr(f"expert-{i}.json", raw)
            archive.writestr(
                "comparison.json", json.dumps(result, ensure_ascii=False, indent=2)
            )
        temp.flush()
        os.link(temp.name, output)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--assignments", type=Path, nargs=2, required=True)
    p.add_argument("--forms", type=Path, nargs=2, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    merge(a.assignments, a.forms, a.output)
    print(a.output)
