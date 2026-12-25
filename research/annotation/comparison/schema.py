"""Строгий раздельный контракт будущей сверки. Только генератор пустых хранилищ."""

import json
import re
from datetime import datetime
from pathlib import Path

VERSION = "S2-blind-comparison-1"
RUBRIC = "b784a3fe72f363b1ab5604811c8002e5c5950a6cd8f7b99235a6278c1ef2b5fc"
NUMERIC = ("0", "1", "2", "3")
OUTCOMES = tuple("O" + str(i) for i in range(1, 7))
SKILLS = tuple("K" + str(i) for i in range(1, 9))
ROLES = ("first", "other", "unclear")
KINDS = (
    "freeze",
    "observability",
    "prediction",
    "primary",
    "resolution",
    "target",
    "timing",
)
HASH = {"type": "string", "pattern": "^[0-9a-f]{64}$", "maxLength": 64}
ID = {"type": "string", "pattern": "^[a-zA-Z0-9_-]{1,64}$", "maxLength": 64}
UTC = {"type": "string", "format": "date-time", "pattern": "Z$"}
NOTE = {"type": "string", "minLength": 1, "maxLength": 1000, "pattern": r"\S"}
MS = {"type": "integer", "minimum": 0}
DURATION = {"type": "integer", "minimum": 1}
RULE = {"const": "S2-expert-web-1"}
SPAN = {"type": "array", "prefixItems": [MS, DURATION], "minItems": 2, "maxItems": 2}
NIL = {"type": "null"}
BOOL = {"type": "boolean"}


def obj(**props):
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(props),
        "properties": props,
    }


def enum(*values):
    return {"enum": list(values)}


def ref(key):
    return {"$ref": "#/$defs/" + key}


def array(item, n=0, unique=False):
    return {"type": "array", "items": item, "minItems": n, "uniqueItems": unique}


def atom(outcome):
    determinate = OUTCOMES if outcome else NUMERIC
    skip = ("ND",) if outcome else ("NA", "ND")
    return {
        "oneOf": [
            obj(value=enum(*determinate), note=NOTE, evidence_ms=SPAN),
            obj(value=enum(*skip), note=NOTE, evidence_ms={"anyOf": [NIL, SPAN]}),
        ]
    }


def response():
    ans = obj(
        role=enum(*ROLES),
        skills=obj(**dict.fromkeys(SKILLS, ref("skill"))),
        outcome=ref("outcome"),
        deal_evidence={"const": "unavailable"},
    )
    ans["if"] = {"properties": {"role": {"const": "unclear"}}}
    nd = {"properties": {"value": {"const": "ND"}}}
    ans["then"] = {"properties": {"skills": {"properties": dict.fromkeys(SKILLS, nd)}}}
    return ans


def targets(outcome):
    categories = OUTCOMES if outcome else NUMERIC
    nulls = ("ND", "unresolved") if outcome else ("NA", "ND", "unresolved")
    return {
        "oneOf": [
            obj(
                category={"const": k},
                observed={"const": True},
                value={"const": k if outcome else int(k)},
            )
            for k in categories
        ]
        + [obj(category=enum(*nulls), observed={"const": False}, value=NIL)]
    }


def row_types():
    # Только координатор соединяет закрытый ключ и случайный input_id.
    # Модели передаётся отдельный allowlist, никогда не документ целиком.
    join = {
        "input_id": ID,
        "manifest_sha256": HASH,
        "media_sha256": HASH,
        "analysis_sha256": HASH,
        "qc_revision": DURATION,
        "qc_version": ID,
        "rubric_version": {"const": "1.1"},
        "rubric_sha256": {"const": RUBRIC},
        "duration_ms": DURATION,
    }
    config = obj(
        model=NOTE,
        model_version=NOTE,
        parameters_sha256=HASH,
        instruction_version=ID,
        instruction_sha256=HASH,
        modality=enum("audio", "text"),
        payload_sha256=HASH,
        prior_exposure=enum("documented", "unknown", "none_known"),
    )
    numbered = dict.fromkeys(SKILLS, enum(*NUMERIC, "NA", "ND", "unresolved"))
    missing = {"properties": {"role": enum("unclear", "unresolved")}}
    resolution = obj(
        **join,
        role=enum(*ROLES, "unresolved"),
        policy=RULE,
        decision_sha256=HASH,
        reviewer_id=ID,
        decided_at=UTC,
        method=enum("consensus", "arbitration"),
        primary_sha256=array(HASH, 2, True),
        blind_to_predictions={"const": True},
        categories=obj(**numbered, outcome=enum(*OUTCOMES, "ND", "unresolved")),
        reasons_sha256=HASH,
        intervals_sha256=HASH,
    )
    resolution.update(
        {
            "if": missing,
            "then": {
                "properties": {
                    "categories": {
                        "properties": dict.fromkeys(SKILLS, enum("ND", "unresolved"))
                    }
                }
            },
        }
    )
    target = obj(
        **join,
        role=enum(*ROLES, "unresolved"),
        policy=RULE,
        decision_sha256=HASH,
        primary_sha256=array(HASH, 2, True),
        exported_at=UTC,
        values=obj(
            **dict.fromkeys(SKILLS, ref("targetK")), outcome=ref("targetOutcome")
        ),
    )
    target.update(
        {
            "if": missing,
            "then": {
                "properties": {
                    "values": {
                        "properties": {
                            key: {"properties": {"category": enum("ND", "unresolved")}}
                            for key in SKILLS
                        }
                    }
                }
            },
        }
    )
    return {
        "freeze": obj(
            **join,
            group_alias=ID,
            contact=DURATION,
            source_cohort=ID,
            dependency_group=ID,
            frozen_at=UTC,
            protocol_sha256=HASH,
            sample_sha256=HASH,
            scope=enum("calibration", "comparison"),
            access_evidence_sha256=HASH,
            policy=RULE,
            assignment_sha256=HASH,
            plan=config,
        ),
        "observability": obj(
            **join,
            recorded_at=UTC,
            fields=obj(
                **dict.fromkeys(
                    SKILLS + ("finish",), enum("E", "P", "L", "U", "N", "X")
                )
            ),
            audit_sha256=HASH,
        ),
        "prediction": obj(
            **join,
            run_id=ID,
            model_spec=config,
            created_at=UTC,
            raw_prediction_sha256=HASH,
            reply=ref("response"),
        ),
        "primary": obj(
            **join,
            expert_id=ID,
            form_version={"const": "S2-review-1.1"},
            assignment_sha256=HASH,
            independent={"const": True},
            raw_form_sha256=HASH,
            submitted_at=UTC,
            reply=ref("response"),
        ),
        "resolution": resolution,
        "target": target,
        "timing": obj(
            slot=ID,
            input_id=ID,
            started_at=UTC,
            stopped_at=UTC,
            initial_ms=MS,
            replay_ms=MS,
            form_ms=MS,
            other_active_ms=MS,
            break_ms=MS,
            briefing_ms=MS,
            valid_first_pass=BOOL,
        ),
    }


def schema():
    defs = {
        "skill": atom(False),
        "outcome": atom(True),
        "response": response(),
        "targetK": targets(False),
        "targetOutcome": targets(True),
    }
    for kind, row in row_types().items():
        defs[kind] = obj(
            schema_version={"const": VERSION}, kind={"const": kind}, rows=array(row)
        )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": defs,
        "oneOf": [ref(key) for key in KINDS],
    }


def empty(kind):
    if kind not in KINDS:
        raise ValueError("Неизвестный тип")
    return {"schema_version": VERSION, "kind": kind, "rows": []}


def utc_timestamp(value):
    """Проверка календаря UTC даже без необязательного расширения jsonschema."""
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z", value
    ):
        raise ValueError("Требуется полное время UTC с суффиксом Z")
    return datetime.fromisoformat(value)


def check_timing(row):
    """Инструктаж, первый проход, повторы и заполнение не должны удваивать время."""
    elapsed = utc_timestamp(row["stopped_at"]) - utc_timestamp(row["started_at"])
    microseconds = (
        elapsed.days * 86400 + elapsed.seconds
    ) * 1000000 + elapsed.microseconds
    spent = sum(
        row[field]
        for field in (
            "initial_ms",
            "replay_ms",
            "form_ms",
            "other_active_ms",
            "break_ms",
            "briefing_ms",
        )
    )
    if microseconds < 0:
        raise ValueError("Конец предшествует началу")
    if row["valid_first_pass"] and (
        row["initial_ms"] <= 0 or abs(microseconds - spent * 1000) >= 1000
    ):
        raise ValueError("Неполный проход или расхождение хронометража")


def check(kind, doc):
    """Формальная проверка одного хранилища. Не даёт прав и не заменяет проверки по исходным байтам."""
    import jsonschema

    checker = jsonschema.FormatChecker()

    @checker.checks("date-time", raises=ValueError)
    def valid_utc(value):
        if isinstance(value, str):
            utc_timestamp(value)
        return True

    validator = jsonschema.Draft202012Validator(schema(), format_checker=checker)
    validator.validate(doc)
    if kind not in KINDS or doc["kind"] != kind:
        raise ValueError("Другой контур")
    for row in doc["rows"]:
        if kind == "timing":
            check_timing(row)
        if kind in ("prediction", "primary"):
            for item in [*row["reply"]["skills"].values(), row["reply"]["outcome"]]:
                span = item["evidence_ms"]
                if (
                    span is not None
                    and not 0 <= span[0] < span[1] <= row["duration_ms"]
                ):
                    raise ValueError("Границы")
        if kind in ("prediction", "freeze"):
            config = row["plan" if kind == "freeze" else "model_spec"]
            if (
                config["modality"] == "audio"
                and row["media_sha256"] != config["payload_sha256"]
            ):
                raise ValueError("Изменился WAV")
            if (
                config["modality"] == "text"
                and row["media_sha256"] == config["payload_sha256"]
            ):
                raise ValueError("Текст требует отдельной версии")


def files():
    data = {
        "stores.schema.json": schema(),
        **{k + ".empty.json": empty(k) for k in KINDS},
    }
    return {
        f: (json.dumps(d, ensure_ascii=False, indent=2) + "\n").encode()
        for f, d in data.items()
    }


if __name__ == "__main__":
    import jsonschema

    jsonschema.Draft202012Validator.check_schema(schema())
    for name, value in files().items():
        if (Path(__file__).parent / name).read_bytes() != value:
            raise ValueError(name)
    for k in KINDS:
        check(k, empty(k))
    print(len(KINDS), "типов. Все шаблоны пусты.")
