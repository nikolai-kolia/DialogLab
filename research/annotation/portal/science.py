"""Рубрика 1.1, первичные бланки, решения и согласие экспертов."""

from collections import Counter, defaultdict
from datetime import datetime
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import sys

ANNOTATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ANNOTATION))
import merge_reviews
from prepare_review import scales, sha

SKILLS = tuple(f"K{i}" for i in range(1, 9))
FIELDS = ("role", *SKILLS, "outcome")
NUMBERS = ("0", "1", "2", "3")
ROLES = [
    ["first", "Первый вступивший в переговоры голос"],
    ["other", "Другой голос переговоров"],
    ["unclear", "Роль неразличима"],
]
POLICY = "S2-expert-web-1"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(data):
    return hashlib.sha256(encode(data)).hexdigest()


def assignment_identity(call, identity, contact):
    version = {k: call[k] for k in ("media_sha256", "analysis_sha256", "qc_revision")}
    return digest([identity, contact, version])


def package(call, expert):
    """Бланк выдаётся на один контакт, чтобы пересекающиеся назначения были сопоставимы."""
    rubric = ANNOTATION / "rubric.md"
    skills, outcomes = scales(rubric)
    contact = {
        "id": call["alias"],
        "group": call["group_alias"],
        "contact": call["contact"],
        "duration": call["duration"],
    }
    identity = {
        "mode": "independent",
        "source": call["source"],
        "rubric_version": "1.1",
        "manifest_sha256": call["manifest_sha256"],
        "rubric_sha256": sha(rubric),
    }
    assignment_hash = assignment_identity(call, identity, contact)
    return {
        **identity,
        "assignment_sha256": assignment_hash,
        "form_version": "S2-review-1.1",
        "expert": expert,
        "calls": [contact],
        "skills": skills,
        "outcomes": outcomes,
        "roles": ROLES,
    }


def validate_draft(pkg, record):
    """Черновик может содержать незаконченные наблюдения и интервалы."""
    check(
        isinstance(record, dict)
        and set(record) == {"role", "skills", "outcome", "deal_evidence"},
        "Неверная схема записи",
    )
    check(
        record["role"] in ["", *(r[0] for r in pkg["roles"])]
        and record["deal_evidence"] == "unavailable",
        "Некорректная роль или статус сделки",
    )
    skills = record["skills"]
    check(isinstance(skills, dict) and set(skills) == set(SKILLS), "Требуются K1–K8")
    for field, item in [*skills.items(), ("outcome", record["outcome"])]:
        check(
            isinstance(item, dict)
            and set(item) == {"value", "note", "start", "end"}
            and all(isinstance(v, str) and len(v) <= 1000 for v in item.values()),
            "Некорректное наблюдение: " + field,
        )
        allowed = (
            merge_reviews.OUTCOMES if field == "outcome" else merge_reviews.RATINGS
        )
        check(
            not item["value"] or item["value"] in allowed,
            "Неизвестная категория: " + field,
        )
    return record


def final_form(pkg, record, at):
    validate_draft(pkg, record)
    form = {k: pkg[k] for k in merge_reviews.TOKEN}
    form.update(status="final", exported_at=at, records={pkg["calls"][0]["id"]: record})
    raw = encode(form)
    merge_reviews.validate(pkg, raw)
    return raw


def observation(row, field):
    return row["outcome"] if field == "outcome" else row["skills"][field]


def comparison(forms):
    """Вход — уже проверенные неизменяемые первичные формы одного контакта."""
    check(len(forms) >= 2, "Нужны минимум две первичные оценки")
    experts = [f["expert"] for f in forms]
    check(len(set(experts)) == len(experts), "Эксперты должны различаться")
    first = forms[0]
    check(len(first["records"]) == 1, "Нужен один контакт")
    cid = next(iter(first["records"]))
    for f in forms:
        check(
            f["status"] == "final"
            and f["mode"] == "independent"
            and list(f["records"]) == [cid]
            and all(f[k] == first[k] for k in merge_reviews.TOKEN if k != "expert"),
            "Несовместимые первичные формы",
        )
    fields = {}
    differences = []
    for field in FIELDS:
        values = {}
        evidence = {}
        for f in forms:
            row = f["records"][cid]
            if field == "role":
                values[f["expert"]] = row["role"]
            else:
                item = observation(row, field)
                values[f["expert"]] = item["value"]
                evidence[f["expert"]] = {k: item[k] for k in ("start", "end", "note")}
        agreed = len(set(values.values())) == 1
        fields[field] = {"values": values, "agreement": agreed, "evidence": evidence}
        if not agreed:
            differences.append(field)
    return {
        "call": cid,
        "assignment_sha256": first["assignment_sha256"],
        "experts": experts,
        "form_sha256": {f["expert"]: digest(f) for f in forms},
        "fields": fields,
        "differences": differences,
    }


def decision_interval(evidence, duration):
    check(
        isinstance(evidence, dict)
        and set(evidence) == {"start", "end"}
        and all(isinstance(v, str) and 0 < len(v) <= 32 for v in evidence.values()),
        "Укажите начало и конец интервала в секундах",
    )
    a, b = (float(evidence[k]) for k in ("start", "end"))
    check(
        duration is not None
        and math.isfinite(a)
        and math.isfinite(b)
        and 0 <= a < b <= duration,
        "Интервал решения вне записи",
    )
    return {"start": evidence["start"], "end": evidence["end"]}


def decide(forms, values, rationale, actor, method, at, duration=None):
    """Отдельная запись решения. Категории, основания и интервалы первичных остаются неизменными."""
    view = comparison(forms)
    check(method in ("consensus", "arbitration"), "Выберите согласование или арбитраж")
    check(
        isinstance(actor, str) and 0 < len(actor.strip()) <= 80,
        "Укажите ответственного за решение",
    )
    check(
        method != "arbitration" or actor not in view["experts"],
        "Арбитр должен отличаться от первичных экспертов",
    )
    check(
        isinstance(at, str) and datetime.fromisoformat(at).tzinfo is not None,
        "Нужно время решения с часовым поясом",
    )
    if isinstance(rationale, str):
        rationale = {"note": rationale, "evidence": {}}
    check(
        isinstance(rationale, dict)
        and set(rationale) == {"note", "evidence"}
        and isinstance(rationale["note"], str)
        and 0 < len(rationale["note"].strip()) <= 3000,
        "Опишите основание решения и результат обсуждения",
    )
    evidence = rationale["evidence"]
    check(
        isinstance(evidence, dict) and set(evidence) <= set(FIELDS),
        "Некорректные поля интервалов решения",
    )
    check(
        isinstance(values, dict) and set(values) == set(FIELDS),
        "Нужны решения по роли, K1–K8 и исходу",
    )
    intervals = {}
    for field, val in values.items():
        allowed = (
            {r[0] for r in ROLES}
            if field == "role"
            else (
                merge_reviews.OUTCOMES if field == "outcome" else merge_reviews.RATINGS
            )
        )
        check(
            isinstance(val, str) and val in allowed | {"unresolved"},
            "Неверное решение: " + field,
        )
        if field in SKILLS and values["role"] in ("unclear", "unresolved"):
            check(
                val in {"ND", "unresolved"},
                "При неустановленной роли нужны ND или unresolved",
            )
        details = view["fields"][field]
        if method == "consensus" and details["agreement"]:
            unanimous = next(iter(details["values"].values()))
            # Changing the agreed seller can invalidate otherwise unanimous scores.
            role_uncertain = field in SKILLS and values["role"] in {
                "unclear",
                "unresolved",
            }
            check(
                val == unanimous or role_uncertain,
                "Изменение единогласного решения требует арбитража: " + field,
            )
        matching = [
            e
            for e in view["experts"]
            if details["values"][e] == val
            and details["evidence"].get(e, {}).get("start")
        ]
        intervals[field] = [
            {"expert": e, **{k: details["evidence"][e][k] for k in ("start", "end")}}
            for e in matching
        ]
        if field in evidence:
            intervals[field].append(
                {"decision": True, **decision_interval(evidence[field], duration)}
            )
        if field != "role" and val not in {"NA", "ND", "unresolved"}:
            check(
                intervals[field],
                "Новому решению нужен доказательный интервал: " + field,
            )
    return {
        "policy": POLICY,
        "method": method,
        "actor": actor,
        "at": at,
        "call": view["call"],
        "assignment_sha256": view["assignment_sha256"],
        "rubric_version": forms[0]["rubric_version"],
        "rubric_sha256": forms[0]["rubric_sha256"],
        "form_sha256": view["form_sha256"],
        "values": dict(values),
        "intervals": intervals,
        "rationale": rationale["note"].strip(),
    }


def pair_metric(pairs, ordinal, groups):
    """Стоимость |i−j| для K эквивалентна |i−j|/3 в отношении каппы."""
    available = NUMBERS if ordinal else tuple(f"O{i}" for i in range(1, 7))
    observed = Counter((a, b) for a, b in pairs if a in available and b in available)
    covered = sum(observed.values())
    result = {
        "contacts": len(pairs),
        "eligible": covered,
        "table": [
            {"left": a, "right": b, "n": n}
            for (a, b), n in sorted(Counter(pairs).items())
        ],
        "exact": None,
        "kappa": None,
        "reason": None,
    }
    comparable_groups = {
        g
        for (a, b), g in zip(pairs, groups, strict=True)
        if a in available and b in available and g is not None
    }
    result["eligible_case_groups"] = (
        len(comparable_groups) if all(g is not None for g in groups) else None
    )
    if ordinal:
        result["mae"] = (
            sum(abs(int(a) - int(b)) * n for (a, b), n in observed.items()) / covered
            if covered
            else None
        )
        result["absolute_distance_counts"] = {
            str(d): sum(
                n for (a, b), n in observed.items() if abs(int(a) - int(b)) == d
            )
            for d in range(4)
        }
    if not covered:
        result["reason"] = "no_comparable_contacts"
        return result
    left, right = Counter(), Counter()
    for (a, b), n in observed.items():
        left[a] += n
        right[b] += n
    result["exact"] = sum(n for (a, b), n in observed.items() if a == b) / covered

    def distance(a, b):
        return abs(int(a) - int(b)) if ordinal else int(a != b)

    expected = sum(
        distance(a, b) * n * m for a, n in left.items() for b, m in right.items()
    )
    if covered < 2:
        result["reason"] = "fewer_than_two_contacts"
    elif result["eligible_case_groups"] == 1:
        result["reason"] = "single_case_group"
    elif expected == 0:
        result["reason"] = "zero_expected_disagreement"
    else:
        disagreement = sum(distance(a, b) * n for (a, b), n in observed.items())
        result["kappa"] = 1 - covered * disagreement / expected
    return result


def agreement(cases, case_groups=None):
    """Каждая пара экспертов анализируется отдельно на пересечении назначений."""
    groups = defaultdict(list)
    seen = set()
    for forms in cases:
        if len(forms) < 2:
            continue
        view = comparison(forms)
        first = forms[0]
        key = (first["source"], first["manifest_sha256"], first["rubric_sha256"])
        check(
            (key, view["call"]) not in seen,
            "Контакт дважды включён в исследование согласия",
        )
        seen.add((key, view["call"]))
        groups[key].append(view)
    strata = []
    for (source, manifest, rubric), views in sorted(groups.items()):
        panel = defaultdict(list)
        for view in views:
            for pair in combinations(sorted(view["experts"]), 2):
                panel[pair].append(view)
        results = []
        for (left, right), contacts in sorted(panel.items()):
            groups_for_pair = [(case_groups or {}).get(v["call"]) for v in contacts]
            metrics = {}
            for field in (*SKILLS, "outcome"):
                pairs = [
                    (
                        v["fields"][field]["values"][left],
                        v["fields"][field]["values"][right],
                    )
                    for v in contacts
                ]
                metrics[field] = pair_metric(pairs, field != "outcome", groups_for_pair)
            results.append(
                {"experts": [left, right], "contacts": len(contacts), "fields": metrics}
            )
        strata.append(
            {
                "source": source,
                "rubric_sha256": rubric,
                "manifest_sha256": manifest,
                "contacts": len(views),
                "pairs": results,
            }
        )
    return {"policy": POLICY, "strata": strata}


def ml_row(call, decision):
    contact = {
        "id": call["alias"],
        "group": call["group_alias"],
        "duration": call["duration"],
        "contact": call["contact"],
    }
    identity = {
        "mode": "independent",
        "source": call["source"],
        "manifest_sha256": call["manifest_sha256"],
        "rubric_sha256": decision["rubric_sha256"],
        "rubric_version": decision["rubric_version"],
    }
    check(
        decision["call"] == call["alias"]
        and decision["assignment_sha256"]
        == assignment_identity(call, identity, contact)
        and (
            "assignment_sha256" not in call
            or call["assignment_sha256"] == decision["assignment_sha256"]
        ),
        "Решение другой версии контакта",
    )
    targets, mask, categories = {}, {}, {}
    for k in (*SKILLS, "outcome"):
        v = decision["values"][k]
        valid = v not in {"NA", "ND", "unresolved"}
        categories[k], mask[k] = v, valid
        targets[k] = (int(v) if k in SKILLS else v) if valid else None
    return {
        "call_id": call.get("call_id", call["alias"]),
        "case_group": call.get("case_group", call["group_alias"]),
        "alias": call["alias"],
        "group_alias": call["group_alias"],
        "contact": call["contact"],
        "source": call["source"],
        "manifest_sha256": call["manifest_sha256"],
        "media_sha256": call["media_sha256"],
        "analysis_sha256": call["analysis_sha256"],
        "qc_revision": call["qc_revision"],
        "rubric_version": decision["rubric_version"],
        "rubric_sha256": decision["rubric_sha256"],
        "assignment_sha256": decision["assignment_sha256"],
        "decision_sha256": digest(decision),
        "policy": decision["policy"],
        "role": decision["values"]["role"],
        "categories": categories,
        "targets": targets,
        "observed": mask,
        "deal_evidence": "unavailable",
        "technical_fixture": call["source"] == "fixture",
    }
