"""Сборка в памяти и проверка единого источника таблиц. Никаких записей в рабочие базы."""

from ..corpus_audit.core import require
from ..corpus_audit.verify import checksum, read
from . import evidence as e
from . import features, plans, recount
from . import registry as r


def aggregates(result):
    sch = {}
    for name, item in result["plans"].items():
        if not name.startswith(("input-", "v2-")):
            continue
        sch[name] = {
            k: item[k]
            for k in (
                "people",
                "block",
                "all",
                "other",
                "forms",
                "other_forms",
                "max_audio_ms",
                "min_audio_ms",
                "team_audio_ms",
                "central_max_ms",
                "central_total_ms",
                "sensitivity",
                "margin_ms",
            )
        }
        sch[name]["ms"] = sorted(row["audio_ms"] for row in item["slots"])
    short = {k: dict(result["groups"][k]) for k in r.GROUP_LABELS}
    for x in short.values():
        x["industry_n"] = len(x.pop("industries"))
        x["voices"] = {str(k): v for k, v in x["voices"].items()}
    # За пределы закрытого реестра не выходят строки, ID, вопросы, хеши WAV и пары.
    return {
        "version": result["version"],
        "base": e.BASE,
        "rubric_sha256": e.PINS["rubric"],
        "prior_sha256": checksum(recount.PRIOR),
        "groups": short,
        "observable": result["observable"],
        "scenarios": sch,
        "cz": e.cz_stats(result["catalogue"]),
        "counts": result["counts"],
        "targeted": result["listening"]["stats"],
        "v1_checks": result["files"]["entries_old"],
        "growth": result["incremental"],
        "extension": {
            n: {k: v for k, v in o.items() if k != "ids"}
            for n, o in result["extension"]["options"].items()
        },
        "features": [
            {
                "feature": a["feature"],
                "SH": a["counts"]["all"]["present"],
                "IB": a["counts"]["ib"]["present"],
            }
            for a in result["features"]
        ],
    }


def collect():
    files = e.inputs()
    previous = read(e.OLD / "registry.json")
    snapshot = read(e.NEST / "audit_inputs.json")
    baseline = read(e.NEW / "baseline.json")
    examples = read(e.NEW / "scenarios.json")
    main = previous["records"][:47]
    ctrl = previous["records"][47:]
    index = {x["code"]: x for x in main}
    links, pcm = e.source_links(main + ctrl, snapshot)
    audio = e.listening(index, links)
    network = read(e.CHECK / "cz_network.json")
    catalog = e.catalogue(
        snapshot, read(e.NEW / "CZ29.json"), read(e.OBS / "cz.json"), network
    )
    require(
        not set(index).intersection(x["id"] for x in catalog)
        and len({x["sha256"] for x in main + ctrl[:1]}) == 48
        and len({x["wav_sha256"] for x in main}) == 47,
        "Смешение источников или дубли",
    )
    scenarios = plans.scenario(main, examples)
    for p in scenarios.values():
        p["rubric_sha256"] = e.PINS["rubric"]
    order = r.assemble(main, ctrl, links, scenarios, audio)
    sets = r.group_rows(main, scenarios)
    require(set(index) == set(links) and len(sets["combined"]) == 36, "Состав копий")
    matrix = r.compare_baseline(sets, baseline, examples["observations"])
    stats = {key: r.describe(rows) for key, rows in sets.items()}
    for x in stats.values():
        x["voices"] = {str(k): v for k, v in x["voices"].items()}
    additions = r.marginal(sets, order)
    files.update(
        rating_inputs="not_collected",
        judgements=r.NOTES,
        owner_questions=r.FOCUS_PIN,
        network=network,
        preflight_sha256=checksum(e.CHECK / "preflight.json"),
        plan_sha256=checksum(e.CHECK / "plan.json"),
        snapshot_sha256=checksum(e.NEST / "audit_inputs.json"),
        features={p.name: h for p, h in features.VERSIONS.items()},
    )
    rights = {
        "accepted_cz": 0,
        "labels": 0,
        "human_reviews": 0,
        "permissions_created": 0,
        "predictions": 0,
        "released": 0,
        "assignments": 0,
        "new_audio": 0,
    }
    require(
        all(
            x["allowed_expert"] is False and x["allowed_training"] is False
            for x in main + ctrl
        )
        and all(
            x["eligible"] is x["audio_received"] is False and x["observable"] is None
            for x in catalog
        ),
        "Граница применения",
    )
    out = {
        "version": "s2-corpus-audit-2",
        "as_of": "2026-12-25",
        "files": files,
        "counts": rights,
        "registry": main,
        "controls": ctrl,
        "groups": stats,
        "observable": matrix,
        "plans": scenarios,
        "second": additions,
        "incremental": r.incremental(sets, additions),
        "extension": r.extension(sets),
        "owner": r.owner(index, audio, scenarios),
        "catalogue": catalog,
        "listening": audio,
        "features": features.inventory(sets, ctrl[1:], catalog),
        "v1_pcm": pcm,
        "provenance": {
            "duplicates": previous["summary"]["duplicates"],
            "components": previous["summary"]["risks"]["components"],
            "listened_v1": previous["summary"]["audio"],
            "v1_ib": previous["summary"]["ib"],
            "roles": previous["summary"]["first_complete_voice"],
        },
    }
    recount.verify(aggregates(out), read(recount.PRIOR))
    return out
