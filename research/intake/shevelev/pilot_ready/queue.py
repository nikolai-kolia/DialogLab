"""Закрытая автономная очередь. Не подключается к редактору, порталу или внешним службам."""

import json
from pathlib import Path
from .clips import AREA, require, sha
from .sources import VERSION, OLD_VERSION, read
from .verify_owner import canonical
from .review import FOCUS, selection
from .case import B

QUESTIONS = {
    "returned": {
        "title": "В 41,00–43,95 с есть адрес, повтор или узнаваемая деталь у любого голоса?",
        "choices": {
            "clear": "Не различаю",
            "risk": "Есть риск",
            "uncertain": "Не уверен",
        },
    },
    "privacy": {
        "title": "Можно ли узнать человека, место или организацию по всей записи, включая голос и фон?",
        "choices": {
            "clear": "Не заметил",
            "risk": "Есть риск",
            "uncertain": "Не уверен",
        },
    },
    "meaning": {
        "title": "Достаточно ли открытой речи, чтобы понять ответ и окончание без догадки?",
        "choices": {
            "clear": "Достаточно",
            "partial": "Только часть",
            "lost": "Нет",
            "uncertain": "Не уверен",
        },
    },
    "focus": {
        "title": "Осталась ли проблема в указанном месте?",
        "choices": {"clear": "Нет", "risk": "Есть проблема", "uncertain": "Не уверен"},
    },
    "version": {
        "title": "Какой вариант оставить кандидатом для последующего QC?",
        "choices": {
            "candidate": "Б для QC",
            "prior": "Сохранить А",
            "hold": "Отложить",
            "uncertain": "Не уверен",
        },
    },
}


def observations(data):
    local = AREA / "local"
    notes = read(local / "owner-notes-1.1.json")
    raw = (local / "request.txt").read_bytes()
    i, j = notes["slice_chars"]
    require(
        notes["verbatim"] == raw.decode()[i:j]
        and sha(raw) == notes["input_sha256"]
        and sha(notes["verbatim"].encode()) == notes["verbatim_sha256"],
        "Проверьте происхождение заметок",
    )
    require(
        notes["formal_qc"] is False
        and not notes["grants"]
        and not notes["is_expert_label"]
        and notes["pair"]["sha256"] == data["files"]["pins"]["pair"]
        and notes["version"] == OLD_VERSION,
        "Другая поставка",
    )
    for c in ("T00", "T01"):
        row = data["rows"][c]
        entry = notes["files"][c]
        require(
            entry["id"] == row["id"]
            and entry["wav_sha256"] == row["wav_sha256"]
            and entry["source_sha256"] == row["sha256"],
            "Сверка сообщения с парой",
        )
    plan = read(local / "queue-plan.json")
    require(
        plan["policy"] == "owner-local-order/1"
        and plan["notes_sha256"] == sha((local / "owner-notes-1.1.json").read_bytes())
        and plan["formal_qc"] is False
        and plan["access_granted"] is False
        and plan["scope"] == "triage_only"
        and plan["target"] == "T01-B",
        "Нет проверенного порядка личной очереди",
    )
    prior = plan["no_replay_if_same_wav"]
    require(
        set(prior) == set(notes["files"]) - {plan["target"][:3]}
        and all(
            notes["files"][c]["full_playback_reported"] is True
            and notes["files"][c]["wav_sha256"] == h
            for c, h in prior.items()
        ),
        "Изменились версия или границы повторной проверки",
    )
    return notes, prior


def manifest(data, bundle):
    short, large = selection(data)
    copies = {}
    cards = {}
    prior, _ = observations(data)
    for code, (hashes, _) in bundle.items():
        row = data["rows"][code[:3]]
        new = code == "T01-B"
        require(hashes["frames"] == row["duration_ms"] * 16, "Длина транспорта")
        copies[code] = dict(
            hashes,
            version=VERSION if new else OLD_VERSION,
            masks=[B] if new else [m["span"] for m in row["masks"]],
            duration=row["duration_ms"],
            parts=row["bounds"],
            name=code + ".wav",
        )
        if code in prior["files"]:
            continue
        lo, hi, focus = FOCUS[code[:3]]
        cards[code] = dict(
            spot=[lo, hi],
            hint=focus,
            questions=["returned", "privacy", "meaning", "version"]
            if new
            else ["privacy", "focus", "meaning"],
        )
    return dict(
        schema="pilot-owner-cards/1",
        copies=copies,
        cards=cards,
        questions=QUESTIONS,
        now=["T01-B"],
        short=[c for c in short if c not in prior["files"]],
        more=[c for c in large if c not in short],
        history={c: f["full_playback_reported"] for c, f in prior["files"].items()},
        probe=dict(
            is_trial=prior["probe"]["owner_claim_only"],
            overall=prior["probe"]["initial_overall_recognizability"],
        ),
        scope="owner_local_only",
    )


def inline(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).replace("<", "\\u003c")


def build_page(data, bundle):
    meta = manifest(data, bundle)
    identifier = sha(canonical(meta))
    base = {k: b for k, (_, b) in bundle.items() if k not in meta["more"]}
    extra = {k: bundle[k][1] for k in meta["more"]}
    folder = Path(__file__).parent
    page = (folder / "review.html").read_text(encoding="utf-8")
    for placeholder, value in {
        "@@CSS@@": (folder / "owner.css").read_text(encoding="utf-8"),
        "@@APP@@": (folder / "owner.js").read_text(encoding="utf-8"),
        "@@QUEUE@@": inline(meta),
        "@@ID@@": identifier,
        "@@SOUND@@": inline(base),
    }.items():
        require(page.count(placeholder) == 1, "Шаблон " + placeholder)
        page = page.replace(placeholder, value)
    return (
        meta,
        page.encode(),
        canonical(dict(schema="pilot-extra/1", manifest=identifier, tracks=extra)),
    )
