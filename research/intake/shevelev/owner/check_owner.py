"""Independent, aggregate-only checks for section 3.1. Reads the private build."""

import csv
import json
import wave
import zipfile
from collections import Counter

import numpy as np
from deliver import DEST, verified
from owner_inputs import HOME, IN, OUT, ROOT, W, digest, enc, read, require, sha, unbox


def check():
    f, mp, q, h = unbox()
    agreed = (IN / "PLAN_V2.md").read_bytes().split("## Тема".encode(), 1)[1]
    require(
        agreed in (ROOT / "docs/THESIS_OUTLINE.md").read_bytes()
        and agreed.split("## План ВКР".encode())[0]
        in (ROOT / "docs/RESEARCH_BRIEF.md").read_bytes(),
        "v2",
    )
    records = list(verified())
    require(len(records) == 47 and len({r["group"] for r in records}) == 42, "coverage")
    summary = OUT / "summary"
    with (summary / "registry.csv").open(encoding="utf-8-sig") as src:
        grid = list(csv.DictReader(src))
    with (summary / "changes.csv").open(encoding="utf-8-sig") as src:
        journal = list(csv.DictReader(src))
    require(
        len(grid) == 53
        and all(
            r["qc"] == "pending" and r["rights"] == "hold" and r["admitted"] == "False"
            for r in grid
        ),
        "QC",
    )
    require(
        len(journal) == 9 and all(r["human_qc"] == "False" for r in journal), "status"
    )
    require(
        read(OUT / "inputs/primary.json")
        | {"assessment": read(OUT / "inputs/assessment.json")}
        == q
        and h == read(OUT / "inputs/reference.json"),
        "provenance",
    )
    for line in (DEST / "SHA256SUMS.txt").read_text().splitlines():
        checksum, name = line.split("  ")
        require(sha(DEST / name) == checksum, "download")
    counts = Counter()

    def measured(key, rr):
        return [
            key,
            len(rr),
            len({r["group"] for r in rr}),
            sum(r["bounds"][-1][1] for r in rr),
        ]

    for key, rr in [
        ("calls", records),
        ("natural_rate", [r for r in records if not r["excluded"]]),
        ("with_masks", [r for r in records if r["masks"]]),
        ("without_masks", [r for r in records if not r["masks"]]),
    ]:
        print(*measured(key, rr))
    with (
        zipfile.ZipFile(DEST / "Owner-Audio.zip") as audio,
        zipfile.ZipFile(DEST / "Owner-Review.zip") as kit,
    ):
        manifest = json.loads(kit.read("Owner/manifest.json"))
        require(
            manifest["release"] == digest(enc(manifest["files"]))
            and all(
                digest(kit.read("Owner/" + k)) == v
                for k, v in manifest["files"].items()
            ),
            "owner archive",
        )
        for r, old in zip(records, f["records"][:47], strict=True):
            c = r["code"]
            d = OUT / c
            require(
                c == old["code"]
                and r["sha"] == old["sha"]
                and kit.read("Owner/records/" + c + ".json") == enc(r),
                "draft",
            )
            require(
                digest(audio.read("Owner/audio/" + c + ".wav")) == r["wav_sha256"],
                "copy",
            )
            with (
                wave.open(str(W / "input" / c / "0.wav")) as original,
                wave.open(str(d / "candidate.wav")) as new,
            ):
                require(original.getparams() == new.getparams(), "PCM header")
                before, after = (
                    np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
                    for w in (original, new)
                )
            masked = np.zeros(before.size, dtype=bool)
            for a, b in r["masks"]:
                masked[a * 16 : b * 16] = True
            require(
                not after[masked].any()
                and np.array_equal(before[~masked], after[~masked]),
                "PCM outside",
            )
            counts["frames"] += int(before.size)
            counts["masked_ms"] += int(masked.sum()) // 16
            counts["more_than_half"] += int(masked.sum() * 2 > before.size)
            counts["masks"] += len(r["masks"])
            counts["extra_voice_codes"] += int(
                len({t["speaker"] for t in r["turns"]} - {"U"}) > 2
            )
            counts["unknown_role_calls"] += int(
                any("role" in w["risks"] for w in r["windows"])
            )
            counts["control_calls"] += int(any(w["control"] for w in r["windows"]))
            counts["tone_hits"] += sum(
                x["reason"] == "tone_edge" for x in r["findings"]
            )
            counts["edit_parts"] += len(r["bounds"])
            for w in r["windows"]:
                counts["windows"] += 1
                counts["question"] += int(w["question"])
                added = "redaction" in w["risks"] and not set(w["previous"]) & {
                    "pii",
                    "masked",
                }
                counts["new_risk"] += int(added)
                if w["control"]:
                    counts["control"] += 1
                    counts["control_ms"] += w["span"][1] - w["span"][0]
                    counts["control_mask"] += int("redaction" in w["risks"])
                    counts["control_new"] += int(added)
                    counts["control_question"] += int(w["question"])
            safe = read(d / "candidate.json")
            require(
                kit.read("Owner/masked_text/" + c + ".json") == enc(safe),
                "candidate text",
            )
            for t, m, u in zip(r["turns"], old["turns"], safe, strict=True):
                counts["rows"] += 1
                counts["changed_words"] += int(t["text"] != m["text"])
                counts["unknown_role"] += int(
                    t["role"] == "unknown" and bool(t["speaker"] != "U" or t["norm"])
                )
                hit = masked[t["start"] * 16 : t["end"] * 16].any()
                counts["hidden"] += int(hit)
                require(not ("pii" in m["flags"] and not hit), "uncovered flag")
                require(
                    set(u) == {"start", "end", "n", "role", "part", "text"}
                    and u["text"] == ("[скрыто]" if hit else t["text"]),
                    "redacted text",
                )
                require(
                    t.get("layer") != "editorial_comment"
                    or t["n"] not in r["analysis"]["participant_turns_provisional"],
                    "editor",
                )
    print(enc(dict(counts)).decode())
    print(
        "reference overlap ms",
        sum(x["context_intersection_with_planned_reference_ms"] for x in mp["quick9"]),
    )
    for sample in read(OUT / "inputs/pilot_diff.json"):
        print(
            "pilot",
            len(sample["primary"]),
            [
                (
                    v,
                    len(sample[v]["rows"]),
                    sample[v]["primary_tokens"],
                    sample[v]["machine_tokens"],
                    [
                        (z["op"], len(z["primary"]), len(z["machine"]))
                        for z in sample[v]["changes"]
                    ],
                )
                for v in ("A", "M")
            ],
        )
    print(
        "audition counts",
        len(read(HOME / "masked_checks.json")["excerpts"]),
        len(read(HOME / "followup.json")["more"]),
    )


if __name__ == "__main__":
    check()
