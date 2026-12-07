"""Явные подтверждения человека, привязанные к ревизии исправлений."""

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

STEPS = {
    "pending": "Ожидает проверки",
    "roles": "Проверены роли",
    "transcript": "Проверена транскрипция",
    "boundaries": "Проверены границы и монтаж",
    "pii": "Проверены персональные данные",
    "human": "Техническая разметка подтверждена человеком",
    "deidentified": "Подготовлена обезличенная версия",
    "expert": "Допущено к экспертной оценке при подтверждённых правах",
}
FLAGS = {"unclear", "overlap", "edit", "pii"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def valid_filename(filename):
    return (
        isinstance(filename, str)
        and 0 < len(filename) <= 255
        and Path(filename).name == filename
        and not any(c in filename for c in "/\\:")
        and filename not in (".", "..")
    )


def evidence_for(step, filename, scope, folder, source_sha):
    if step not in ("deidentified", "expert"):
        return None
    require(valid_filename(filename), "Укажите имя файла из папки evidence")
    path = (folder / filename).resolve()
    require(
        path.parent == folder.resolve() and path.is_file() and path.stat().st_size > 0,
        "Файл основания отсутствует в evidence",
    )
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    require(digest != source_sha, "Предоставлена исходная запись")
    require(
        isinstance(scope, str) and 0 < len(scope.strip()) <= 500,
        "Опишите состав копии или получателей и пределы разрешения",
    )
    return {"file": filename, "sha256": digest, "scope": scope.strip()}


def experts(value):
    require(
        isinstance(value, list)
        and 0 < len(value) <= 100
        and all(
            isinstance(v, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", v)
            for v in value
        )
        and len(value) == len(set(value)),
        "Укажите отдельные коды допущенных экспертов",
    )
    return value


def clearance(source_sha, events, rev):
    if current(events, rev) != "expert":
        return None
    data = {e["step"]: e["evidence"] for e in events if e["revision"] == rev}
    copy, grant = data["deidentified"], data["expert"]
    return {
        "source_sha256": source_sha,
        "review_wav": "evidence/" + copy["file"],
        "review_sha256": copy["sha256"],
        "permission_ref": "evidence/" + grant["file"],
        "permission_sha256": grant["sha256"],
        "authorized_experts": experts(grant["authorized_experts"]),
        "human_reviewed": True,
        "audio_pii_cleared": True,
    }


def history(db, key):
    return [
        json.loads(row[0])
        for row in db.execute(
            "SELECT event FROM qc_events WHERE source=? ORDER BY seq", (key,)
        )
    ]


def current(events, rev):
    return next(
        (e["step"] for e in reversed(events) if e["revision"] == rev), "pending"
    )


def review_event(step, rev, reviewer, confirmation, when, evidence):
    require(
        step in STEPS
        and confirmation is True
        and isinstance(reviewer, str)
        and 0 < len(reviewer.strip()) <= 80,
        "Укажите проверяющего и подтвердите выполнение",
    )
    return dict(
        step=step,
        revision=rev,
        reviewer=reviewer.strip(),
        confirmed=True,
        at=when,
        evidence=evidence,
    )


def validate_history(events, rev):
    require(isinstance(events, list), "Некорректная история QC")
    prev_rev = 0
    stage = "pending"
    for e in events:
        require(
            isinstance(e, dict)
            and set(e)
            == {"step", "revision", "reviewer", "confirmed", "at", "evidence"},
            "Поля подтверждения QC",
        )
        r = e["revision"]
        step = e["step"]
        require(
            type(r) is int and prev_rev <= r <= rev and r > 0, "Неверная ревизия QC"
        )
        if r != prev_rev:
            if stage != "pending":
                require(
                    step == "pending" and r == prev_rev + 1,
                    "Пропущено переоткрытие проверки",
                )
            elif step == "pending":
                raise ValueError("Повторное переоткрытие")
            stage = "pending"
        expected = list(STEPS).index(stage) + 1
        require(
            (step == "pending" and r > prev_rev and prev_rev > 0)
            or (expected < len(STEPS) and step == list(STEPS)[expected]),
            "Порядок подтверждений QC",
        )
        review_event(step, r, e["reviewer"], e["confirmed"], e["at"], e["evidence"])
        require(
            datetime.fromisoformat(e["at"]).tzinfo is not None,
            "Дата без часового пояса",
        )
        proof = e["evidence"]
        if step in ("expert", "deidentified"):
            require(
                isinstance(proof, dict)
                and set(proof)
                == (
                    {"file", "sha256", "scope", "authorized_experts"}
                    if step == "expert"
                    else {"file", "sha256", "scope"}
                )
                and isinstance(proof["sha256"], str)
                and re.fullmatch(r"[a-f0-9]{64}", proof["sha256"])
                and valid_filename(proof["file"])
                and isinstance(proof["scope"], str)
                and 0 < len(proof["scope"].strip()) <= 500,
                "Нет основания допуска",
            )
            if step == "expert":
                experts(proof["authorized_experts"])
        else:
            require(proof is None, "Неожиданное основание")
        stage = step
        prev_rev = r
    require(
        prev_rev == rev or stage == "pending", "Исправления без переоткрытия проверки"
    )
