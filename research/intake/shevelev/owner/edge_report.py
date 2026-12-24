"""Create an independent offline view from verified masked WAVs only."""

import base64
import os
from pathlib import Path

from deliver import clip
from edge_audit import (
    AUDIT,
    HTML,
    OUT,
    TARGET,
    decode,
    digest,
    emit,
    enc,
    require,
    sha,
)
from owner_inputs import read

HERE = Path(__file__).resolve().parent
EMBED = {"T00", "T01", "T07", "T33", "T34", "T35", "T40"}


def package():
    metrics = read(AUDIT / "priority.json")
    require(read(AUDIT / "summary.json")["html"] == HTML, "source")
    ranked = read(AUDIT / "risk.json")
    visits = {}
    preview = {}
    for row in ranked:
        c = row["code"]
        bundle = read(AUDIT / (c + ".json"))
        expected = bundle["verification"]["wav_sha256"]
        path = OUT / c / "candidate.wav"
        require(sha(path) == expected, "candidate")
        edges = bundle["edges"]
        masks = [e["mask"] for e in edges]
        require(masks == read(OUT / c / "record.json")["masks"], "mask map")
        for edge in edges:
            for k in ("before", "after"):
                side = edge[k]
                a, b = side["span"]
                if a == b or not side["nonzero"]:
                    continue
                require(
                    not any(i < b and a < j for i, j in masks),
                    "preview intersects mask",
                )
                if c in EMBED:
                    key = f"{c}/{a}/{b}"
                    if key not in preview:
                        preview[key] = clip(path, a, b)
                    side["audio"] = key
        visits[c] = {"sha": expected, "edges": edges}
    for x in metrics:
        x["idx"] = next(
            i
            for i, t in enumerate(visits[x["code"]]["edges"])
            if t["mask"] == x["mask"]
        )
        del x["union_inputs"]
    return {"visits": visits, "wave": preview, "priority": metrics, "risk": ranked}


def export():
    os.umask(0o077)
    payload = package()
    template = (HERE / "edges.html").read_text(encoding="utf-8")
    require(template.count("__DATA__") == 1, "template")
    content = template.replace(
        "__DATA__", enc(payload).decode().replace("<", r"\u003c")
    ).encode()
    require(len(content) < 30 * 2**20, "size")
    emit(TARGET / "Edges.html", content)
    print(len(content), digest(content), len(payload["wave"]), "distinct excerpts")
    # Keep the original downloadable report intact, including its indices.
    for row in payload["risk"]:
        c = row["code"]
        r = read(OUT / c / "record.json")
        for e in payload["visits"][c]["edges"]:
            for key in ("before", "after"):
                side = e[key]
                if not side.get("audio"):
                    continue
                y = decode(base64.b64decode(payload["wave"][side["audio"]]))
                a, b = side["span"]
                start, end = r["bounds"][side["part"] - 1]
                require(start <= a < b <= end, "edit")
                require(
                    y.tobytes()
                    == (OUT / c / "candidate.wav").read_bytes()[
                        44 + 32 * a : 44 + 32 * b
                    ],
                    "excerpt PCM",
                )


if __name__ == "__main__":
    export()
