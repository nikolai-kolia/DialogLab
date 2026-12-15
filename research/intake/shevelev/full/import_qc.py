"""Read a sealed machine package and optional owner review into separate QC history."""

import argparse
import hashlib
import json
import sys
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "research/intake/shevelev/editor"))
import server
from intake import load_batch, require, sha


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


def loadfile(path):
    return json.loads(path.read_bytes())


def valid_copy(raw, data):
    if raw is None:
        return {"edits": {}, "marks": {}}
    obj = json.loads(raw)
    require(
        set(obj) == {"format", "checksum", "payload"}
        and obj["format"] == "DialogLab-owner-1"
        and checksum(obj["payload"].encode()) == obj["checksum"],
        "Повреждён файл правок",
    )
    doc = json.loads(obj["payload"])
    require(
        set(doc) == {"lock", "edits", "marks"} and doc["lock"] == data["lock"],
        "Другая версия комплекта",
    )
    rec = {r["code"]: r for r in data["records"]}
    keys = {w["key"] for r in rec.values() for w in r["windows"]}
    for k, v in doc["marks"].items():
        require(k in keys and v in ("keep", "unsure", "edit"), "Неверная отметка")
    for key, t in doc["edits"].items():
        code, n = key.split("/")
        require(
            code in rec and str(int(n)) == n and 0 <= int(n) < len(rec[code]["turns"]),
            "Чужая реплика",
        )
        r = rec[code]
        p = r["turns"][int(n)]["part"]
        a, b = r["bounds"][p - 1]
        require(
            set(t) == {"start", "end", "role", "speaker", "text", "flags"}
            and t["role"] in server.ROLES
            and type(t["speaker"]) is str
            and len(t["speaker"]) == 1
            and t["speaker"] in "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "Голос или роль",
        )
        require(
            type(t["start"]) is type(t["end"]) is int
            and a <= t["start"] < t["end"] <= b
            and type(t["text"]) is str
            and len(t["text"]) <= 10000,
            "Текст или время",
        )
        require(
            type(t["flags"]) is list
            and set(t["flags"]) <= {"noise", "music", "masked", *server.qc.FLAGS}
            and len(set(t["flags"])) == len(t["flags"]),
            "Флаги",
        )
    return doc


def prepare(review=None):
    hashes = loadfile(HERE / "checksums.json")
    require(
        set(hashes) == {"machine.json", "proposed.json", "differences.json"}
        and all(sha(HERE / k) == v for k, v in hashes.items()),
        "Ошибка контрольной суммы",
    )
    data = loadfile(HERE / "machine.json")
    lock = data.pop("lock")
    require(
        checksum(
            json.dumps(
                data,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        )
        == lock
        and data["format"] == "DialogLab-full-machine-1"
        and data["method"] == "dl-full-1",
        "Ошибка версии",
    )
    data["lock"] = lock
    doc = valid_copy(review, data)
    batch = BASE / "data/raw/shevelev" / data["batch"]
    require(
        sha(batch / "receipt.json") == data["intake"]
        and sha(batch / "metadata/manifest.json") == data["manifest"],
        "Другая поставка",
    )
    _, rows, edits = load_batch(batch)
    records = data["records"]
    expected = set(rows) | {"IB01", "IB02", "IB03", "IB04", "IB05"}
    ids = [r["id"] for r in records] + data["missing"]
    require(
        set(ids) == expected
        and len(ids) == len(expected)
        and len({r["code"] for r in records}) == len(records),
        "Неполный список или повтор ID",
    )
    sources = {}
    audio = {}
    for r in records:
        cid = r["id"]
        if cid not in rows:
            require(r["kind"] == "calibration" and not r["media"], "Ошибка IB")
            continue
        row = rows[cid]
        path = batch / row["path"]
        require(
            [sha(path)] == r["sha"] == [row["sha256"]]
            and row["case_group"] == r["group"],
            "Ошибка аудио",
        )
        source, _ = server.load_source(batch, data["intake"], row, edits[cid])
        require(
            source["analysis_sha256"] == r["oldsha"]
            and r["bounds"] == [[p["start"], p["end"]] for p in source["parts"]],
            "ASR или склейка",
        )
        parts = r["qc"]
        server.validate(parts, source)
        for part in parts:
            require(
                all(
                    role == "unknown"
                    for roles in part["cluster_roles"].values()
                    for role in roles.values()
                ),
                "Назначен кластер",
            )
            part["turns"] = []
        for i, t in enumerate(r["turns"]):
            v = doc["edits"].get(r["code"] + "/" + str(i), t)
            parts[t["part"] - 1]["turns"].append(
                {
                    **{k: v[k] for k in ("start", "end", "text", "role")},
                    "flags": sorted(set(v["flags"]) & server.qc.FLAGS),
                }
            )
        server.validate(parts, source)
        sources[cid] = (source, parts)
        audio[cid] = path
    require(sources, "Нет SH")
    return lock, sources, audio


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8772)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    file = HERE / "review.json"
    raw = file.read_bytes() if file.exists() else None
    lock, items, media = prepare(raw)
    print("Проверено SH", len(items), "Версия", lock[:12], flush=True)
    if args.check:
        return
    folder = HERE / "work" / checksum(lock.encode() + (raw or b""))[:24]
    store = server.Store(folder / "revisions.sqlite3")
    if raw is not None:
        p = folder / "review.json"
        if not p.exists():
            with p.open("xb") as f:
                f.write(raw)
        require(p.read_bytes() == raw, "Изменена входная копия")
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
        ("127.0.0.1", args.port), server.handler_for(items, media, store)
    ) as http:
        url = f"http://127.0.0.1:{http.server_port}/"
        print(url, store.path, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        http.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
    ) as err:
        print("Ошибка комплекта или правок.", type(err).__name__, file=sys.stderr)
        sys.exit(1)
