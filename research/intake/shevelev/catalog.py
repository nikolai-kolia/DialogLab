"""Публичные производные с явным белым списком полей. Первичные заметки остаются в поставке."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from intake import ROOT, load_batch, require, sha

DATA = ROOT / "research/data"


def write_json(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def catalog(batch, output):
    receipt, rows, edits = load_batch(batch)
    groups = Counter(r["case_group"] for r in rows.values())
    duplicates = Counter(r["pcm_sha256"] for r in rows.values())
    manifest = []
    quality = []
    pilot = []
    prior_notes = json.loads(
        (Path(__file__).with_name("review_evidence.json")).read_bytes()
    )
    hints = (
        prior_notes["by_id"]
        if receipt["metadata_sha256"]["manifest.json"] == prior_notes["manifest_sha256"]
        else {}
    )
    for cid, r in sorted(rows.items()):
        bakery = r["origin"] == "исходящие звонки автора от своей пекарни"
        received = cid in receipt["checked_ids"]
        record = {
            k: r[k]
            for k in (
                "call_id",
                "case_group",
                "catalog_call_id",
                "video_id",
                "youtube_url",
                "youtube_publication_date",
                "audio_publication_url",
                "timestamp_url",
                "sector",
                "origin",
                "direction_at_seller",
                "scope",
                "native_publication_edits",
                "n_frames",
                "channels",
                "sample_rate_hz",
                "codec",
                "pcm_bits",
                "duration_s",
                "sha256",
                "pcm_sha256",
            )
        }
        record.update(
            source_id="SH",
            kind=r["path"].split("/")[0],
            campaign_id="SH-bakery" if bakery else None,
            seller_id="SH-presenter"
            if bakery or r["origin"] == "исходящие звонки автора в компании"
            else None,
            recurring_presenter_id="SH-presenter",
            client_id=None,
            permission_status=r["research_permission"],
            acoustic_policy=r["acoustic_use"],
            crm_outcome="unknown",
            prior_verification=r["verification"],
            prior_method=r["verification_method"],
            calibration=cid in {"w59VrNk4Ib0-07", "w59VrNk4Ib0-10"},
            segments=[],
        )
        for e in edits[cid]:
            record["segments"].append(
                {
                    "part": int(e["segment"]),
                    "source_s": [float(e["source_start_s"]), float(e["source_end_s"])],
                    "clip_frames": [
                        int(e["clip_start_frame"]),
                        int(e["clip_end_frame_exclusive"]),
                    ],
                    "pcm_sha256": e["pcm_sha256"],
                }
            )
        manifest.append(record)
        path = (
            ROOT / "data/interim/shevelev" / batch.name / "analysis" / (cid + ".json")
        )
        processed = received and path.exists()
        if processed:
            a = json.loads(path.read_bytes())
            require(
                a["source_sha256"] == r["sha256"]
                and a["input_receipt"] == sha(batch / "receipt.json"),
                "Чужая версия анализа",
            )
            pilot.append(
                {
                    "call_id": cid,
                    "analysis_sha256": sha(path),
                    "adapter_sha256": a["versions"]["adapter_sha256"],
                    "mixed_asr_tokens": a["mixed_text_tokens"],
                    "per_segment": [
                        {
                            "part": p["segment"],
                            "correlation_lr": round(p["stereo_correlation"], 4)
                            if p["stereo_correlation"] is not None
                            else None,
                            "anonymous_clusters": len(
                                {v["cluster"] for v in p["anonymous_clusters"]}
                            )
                            if p["anonymous_clusters"] is not None
                            else None,
                            "diar_intervals": len(p["anonymous_clusters"])
                            if p["anonymous_clusters"] is not None
                            else None,
                            "energy_active_s": round(
                                sum(b - a for a, b in p["vad_s"]), 2
                            )
                            if p["vad_s"] is not None
                            else None,
                        }
                        for p in a["parts"]
                    ],
                }
            )
        # Это координаторская сверка именно данной копии, не метки из ASR.
        finding = prior_notes["pilot_content_checks"].get(cid)
        observed = None
        if processed and finding and finding["source_sha256"] == r["sha256"]:
            evidence = json.dumps(
                [part["asr_windows"] for part in a["parts"]],
                ensure_ascii=False,
                sort_keys=True,
            ).encode()
            if hashlib.sha256(evidence).hexdigest() == finding["asr_sha256"]:
                observed = finding
        reasons = []
        if not received:
            reasons.append("audio_missing")
        if r["scope"] == "excerpt_one":
            reasons.append("one_side_context_only")
        elif r["scope"] != "published":
            reasons.append("partial")
        if r["scope"] == "excerpt_speed":
            reasons.append("speed_changed")
        if r["splice_count"]:
            reasons.append("splice_boundaries")
        if duplicates[r["pcm_sha256"]] > 1:
            reasons.append("duplicate_pcm")
        if groups[r["case_group"]] > 1:
            reasons.append("linked_contacts")
        reasons += [
            "roles_unverified",
            "human_qc_pending",
            "pii_clearance_pending",
            "expert_access_pending",
        ]
        quality.append(
            {
                "call_id": cid,
                "source_review_cautions": "|".join(hints.get(cid, [])),
                "case_group": r["case_group"],
                "received": received,
                "technical_pass": received,
                "content_checked_local": bool(observed),
                "human_reviewed": False,
                "deidentified": False,
                "annotation_admitted": False,
                "experiments_admitted": False,
                "other_party_prior": r["two_party_in_clip"],
                "both_audible": "unverified",
                "seller_client_roles": "unverified",
                "completeness": r["scope"],
                "full_original_confirmed": False,
                "splice_count": r["splice_count"],
                "speed_changed": r["scope"] == "excerpt_speed",
                "music_presenter": "unchecked",
                "asr_quality": "unscored" if processed else "not_run",
                "spoken_pii": observed["spoken_pii"] if observed else "unchecked",
                "outcome_evidence": observed["outcome_evidence"]
                if observed
                else "not_locally_checked",
                "exact_pcm_duplicate": duplicates[r["pcm_sha256"]] > 1,
                "group_size": groups[r["case_group"]],
                "text_use": "mixed_asr_qc_only" if processed else "pending",
                "acoustic_use": "exclude_natural_timing_pitch"
                if r["scope"] == "excerpt_speed"
                else "segment_mix_qc_only"
                if processed
                else "pending_segment_qc",
                "reasons": "|".join(reasons),
            }
        )
    output.mkdir(parents=True, exist_ok=True)
    write_json(
        output / "shevelev_manifest.json",
        {
            "version": "SH-intake-1",
            "source_profile": {
                "language": "ru",
                "publisher": "Олег Шевелев / olegcloser",
                "audio_layout": "published_stereo_mix",
                "publication_date_field": "youtube_publication_date",
                "rights_evidence": "HANDOFF_TO_DIALOGLAB.md; see delivery.metadata_sha256",
                "expert_access": "unconfirmed",
                "redistribution": "unconfirmed",
                "model_training": "unconfirmed",
                "participant_consent": "unknown",
                "working_transcripts": "local_unverified_asr_if_processed",
            },
            "delivery": receipt,
            "records": manifest,
        },
    )
    write_json(output / "shevelev_signal_summary.json", pilot)
    with (output / "shevelev_quality.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, quality[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(quality)
    ib = json.loads((DATA / "data_manifest.json").read_bytes())["pilot"][
        "conversations"
    ]
    index = [
        {
            "source_id": "IB",
            "call_id": c["id"],
            "case_group": c["id"],
            "seller_id": None,
            "client_id": None,
            "campaign_id": "IB-platform",
            "video_id": None,
            "calibration": True,
        }
        for c in ib
    ]
    index.extend(
        [
            {
                k: r[k]
                for k in (
                    "source_id",
                    "call_id",
                    "case_group",
                    "seller_id",
                    "client_id",
                    "campaign_id",
                    "video_id",
                    "calibration",
                )
            }
            for r in manifest
        ]
    )
    write_json(
        output / "corpus_index.json",
        {
            "version": "S2-review-1",
            "sources": {"IB": "data_manifest.json", "SH": "shevelev_manifest.json"},
            "records": index,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch", type=Path, required=True)
    p.add_argument("--output", type=Path, default=DATA)
    a = p.parse_args()
    catalog(a.batch, a.output)
