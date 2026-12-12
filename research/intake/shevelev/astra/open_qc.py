"""Открыть пилот в установленном Windows QC, используя отдельную историю."""

import argparse
import json
import sys
import webbrowser
from hashlib import sha256
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "research/intake/shevelev/editor"))
import server
from intake import load_batch, require, sha


def start(port, auto_open):
    bundle = json.loads((HERE / "pilot.json").read_bytes())
    lock = HERE / "blind.sha256.json"
    require(
        sha(lock)
        == bundle["lock"]
        == "bc438485445c40b7295d24f7a6ef2792946d088ce51f107cc7372e67a052241a",
        "Неверная версия прохода",
    )
    hashes = json.loads(lock.read_bytes())
    require(len(hashes) == len(bundle["calls"]) == 6, "Неполный комплект")
    path = HERE / "review.json"
    require(
        not path.exists() or path.is_file() and path.stat().st_size <= 8000000,
        "Проверьте размер review.json",
    )
    raw = path.read_bytes() if path.is_file() else None
    if raw is not None:
        review = json.loads(raw)
        require(
            review["format"] == "DialogLab-Astra-review-1"
            and review["lock"] == bundle["lock"]
            and len(review["records"]) == len(bundle["calls"]),
            "Неверная копия очереди",
        )
    items = {}
    media = {}
    batch = BASE / "data/raw/shevelev" / bundle["calls"][0]["qc"]["batch"]
    require(
        (batch / "receipt.json").is_file(),
        "Сначала запустите обычный launcher.bat для установки звука и анализа.",
    )
    _, rows, edits = load_batch(batch)
    for i, c in enumerate(bundle["calls"]):
        draft = c["qc"]
        cid = draft["call_id"]
        row = rows[cid]
        flac = batch / row["path"]
        require(sha(flac) == row["sha256"], "Изменён FLAC")
        source, initial = server.load_source(
            batch, sha(batch / "receipt.json"), row, edits[cid]
        )
        require(
            sha(HERE / "blind" / (cid + ".json"))
            == c["blind_sha256"]
            == hashes[cid + ".json"],
            "Изменён исходный проход Astra",
        )
        blind = json.loads((HERE / "blind" / (cid + ".json")).read_bytes())
        require(
            blind["source_sha256"] == row["sha256"]
            and blind["version"] == bundle["version"]
            and blind["call_id"] == cid,
            "Ошибка происхождения",
        )
        for part, evidence in zip(draft["parts"], blind["parts"], strict=True):
            require(
                part["turns"]
                == [
                    {k: t[k] for k in ("start", "end", "text", "role", "flags")}
                    for t in evidence["turns"]
                ],
                "Изменён черновик",
            )
            require(
                all(
                    role == "unknown"
                    for mode in part["cluster_roles"].values()
                    for role in mode.values()
                ),
                "Запрещено подменять роли кластеров",
            )
        if raw is not None:
            rec = review["records"][i]
            require(
                rec["id"] == cid and len(rec["parts"]) == len(draft["parts"]),
                "Неверный ID",
            )
            for part, turns in zip(draft["parts"], rec["parts"], strict=True):
                require(len(turns) == len(part["turns"]), "Неверное количество реплик")
                require(
                    all(
                        t["speaker"] in ("A", "B", "C", "D", "E", "F", "U")
                        for t in turns
                    ),
                    "Неизвестный голос",
                )
                part["turns"] = [
                    {k: v for k, v in t.items() if k != "speaker"} for t in turns
                ]
        server.validate_export(draft, source)
        require(
            not draft["events"]
            and draft["base_revision"] == 0
            and draft["qc_state"] == "pending",
            "Нужен машинный черновик",
        )
        items[cid] = (source, draft["parts"])
        media[cid] = flac
    key = sha256(
        (
            sha(HERE / "pilot.json")
            + (sha256(raw).hexdigest() if raw is not None else "")
        ).encode()
    ).hexdigest()[:20]
    require(len(items) == 6, "Повтор записи")
    store = server.Store(HERE / "work" / key / "revisions.sqlite3")
    if raw is not None:
        snapshot = store.path.parent / "review.json"
        if not snapshot.exists():
            with snapshot.open("xb") as fp:
                fp.write(raw)
        require(
            snapshot.read_bytes() == raw, "Изменена входная копия, откройте резервную"
        )
    for source, initial in items.values():
        if not store.read(source, initial)["revision"]:
            store.save(
                source,
                {
                    "revision": 0,
                    "analysis_sha256": source["analysis_sha256"],
                    "parts": initial,
                },
            )
    with ThreadingHTTPServer(
        ("127.0.0.1", port), server.handler_for(items, media, store)
    ) as http:
        url = f"http://127.0.0.1:{port}/"
        print("Astra · отдельная копия QC", url, store.path, flush=True)
        if auto_open:
            webbrowser.open(url)
        http.serve_forever()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--port", default=8769, type=int)
    args = p.parse_args()
    try:
        start(args.port, not args.no_browser)
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print("Ошибка проверки комплекта:", exc, file=sys.stderr)
        sys.exit(1)
