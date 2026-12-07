"""Проверить поставку Shevelev и опубликовать целую версию в приватном локальном каталоге."""

import argparse
import csv
import errno
import hashlib
import io
import json
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "data/raw/shevelev"
METADATA = (
    "manifest.json",
    "manifest.csv",
    "edit_map.csv",
    "catalog_coverage.csv",
    "HANDOFF_TO_DIALOGLAB.md",
    "INTAKE_REVIEW.md",
)
ID = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def csv_rows(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def inspect_zip(z):
    seen = set()
    total = 0
    for entry in z.infolist():
        name = entry.filename
        parts = PurePosixPath(name)
        require(
            name not in seen
            and not parts.is_absolute()
            and ".." not in parts.parts
            and "\\" not in name
            and ":" not in name
            and parts.as_posix() == name.rstrip("/"),
            "Небезопасный или повторный путь ZIP",
        )
        require(
            not stat.S_ISLNK(entry.external_attr >> 16) and not entry.flag_bits & 1,
            "Ссылка или зашифрованный файл ZIP",
        )
        seen.add(name)
        total += entry.file_size
        require(
            entry.file_size <= 512 * 1024**2 and total <= 4 * 1024**3,
            "Поставка превышает лимит размера",
        )
        if name in METADATA:
            require(entry.file_size <= 16 * 1024**2, "Слишком большой файл описания")


def unique(rows, key):
    index = {r[key]: r for r in rows}
    require(len(index) == len(rows), "Повтор " + key)
    return index


def read_catalog(meta):
    records = json.loads(meta["manifest.json"])
    rows = unique(records, "call_id")
    other = unique(csv_rows(meta["manifest.csv"]), "call_id")
    require(rows and rows.keys() == other.keys(), "ID JSON/CSV расходятся")
    edits = {cid: [] for cid in rows}
    for e in csv_rows(meta["edit_map.csv"]):
        require(e["call_id"] in rows, "Неизвестный call_id карты")
        edits[e["call_id"]].append(e)
    paths = set()
    for cid, r in rows.items():
        require(
            ID.fullmatch(cid)
            and ID.fullmatch(r["case_group"])
            and ID.fullmatch(r["video_id"]),
            "Недопустимый ID",
        )
        require(
            r["path"] in [f"calls/{cid}.flac", f"context/{cid}.flac"]
            and r["path"] not in paths,
            "Недопустимый путь FLAC",
        )
        paths.add(r["path"])
        copy = other[cid]
        require(copy.keys() == r.keys(), f"{cid}: поля CSV и JSON различаются")
        for k, v in r.items():
            same = (
                json.loads(copy[k]) == v if isinstance(v, list) else copy[k] == str(v)
            )
            require(same, f"{cid}: разные значения поля {k}")
        require(
            r["codec"] == "FLAC"
            and (r["sample_rate_hz"], r["channels"], r["pcm_bits"]) == (44100, 2, 16),
            f"{cid}: неподдерживаемая схема исходного звука",
        )
        fs = r["sample_rate_hz"]
        n = r["n_frames"]
        require(
            0 < n <= fs * 3600 and abs(n - r["duration_s"] * fs) <= 1,
            "Несогласованная длительность",
        )
        require(
            HASH.fullmatch(r["sha256"]) and HASH.fullmatch(r["pcm_sha256"]),
            "Формат хеша",
        )
        require(
            r["scope"] in {"published", "excerpt", "excerpt_speed", "excerpt_one"}
            and (r["scope"] == "excerpt_speed")
            == (r["acoustic_use"] == "exclude_rate_pauses_pitch"),
            "Неизвестная политика акустики",
        )
        segs = sorted(edits[cid], key=lambda e: int(e["segment"]))
        edits[cid] = segs
        require(
            len(segs) == r["splice_count"] + 1 == len(r["source_ranges_s"]),
            f"{cid}: число интервалов",
        )
        pos = 0
        previous_end = None
        for i, (e, (a, b)) in enumerate(
            zip(segs, r["source_ranges_s"], strict=True), 1
        ):
            end = int(e["clip_end_frame_exclusive"])
            start = int(e["clip_start_frame"])
            require(
                e["case_group"] == r["case_group"]
                and int(e["segment"]) == i
                and start == pos < end
                and HASH.fullmatch(e["pcm_sha256"]),
                f"{cid}: карта кадров",
            )
            require(
                (a, b) == (float(e["source_start_s"]), float(e["source_end_s"]))
                and 0 <= a < b
                and abs((b - a) * fs - (end - start)) <= 1
                and abs(float(e["clip_start_s"]) * fs - start) <= 1
                and abs(float(e["clip_end_s"]) * fs - end) <= 1,
                f"{cid}: координаты источника",
            )
            if previous_end is not None:
                require(
                    a >= previous_end
                    and abs(a - previous_end - float(e["removed_since_previous_s"]))
                    < 0.011,
                    "Длительность удалённого промежутка",
                )
            previous_end = b
            pos = end
        require(pos == n, f"{cid}: неполное покрытие кадров")
    covered = []
    for entry in csv_rows(meta["catalog_coverage.csv"]):
        if entry["status"] in {"exported", "additional_call_exported"}:
            ids = json.loads(entry["audio_ids"])
            require(
                isinstance(ids, list) and ids, "Пустая экспортированная запись каталога"
            )
            for cid in ids:
                require(
                    cid in rows
                    and rows[cid]["video_id"] == entry["video_id"]
                    and rows[cid]["catalog_call_id"] == entry["catalog_call_id"],
                    "Связь с исходным каталогом",
                )
            covered.extend(ids)
        else:
            require(
                entry["status"]
                in {"source_unavailable", "excluded_after_content_check"}
                and entry["audio_ids"] == "unknown",
                "Неизвестный статус исходного каталога",
            )
    require(sorted(covered) == sorted(rows), "Неполное или повторное покрытие каталога")
    return rows, edits


def decode_checked(path, row, segments):
    require(sha(path) == row["sha256"], f"{row['call_id']}: неверный SHA-256 FLAC")
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-f",
                "flac",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ]
        )
    )["streams"]
    require(len(info) == 1, "Ожидался один звуковой поток")
    s = info[0]
    require(
        (
            s["codec_name"],
            int(s["sample_rate"]),
            s["channels"],
            int(s["bits_per_raw_sample"]),
        )
        == ("flac", row["sample_rate_hz"], row["channels"], row["pcm_bits"]),
        "Неверный тип, частота, каналы или разрядность",
    )
    with subprocess.Popen(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-f",
            "flac",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-f",
            "s16le",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
    ) as proc:
        try:
            total = hashlib.sha256()
            for seg in segments:
                left = (
                    int(seg["clip_end_frame_exclusive"]) - int(seg["clip_start_frame"])
                ) * 4
                h = hashlib.sha256()
                while left:
                    block = proc.stdout.read(min(left, 1024**2))
                    require(block, "Преждевременный конец PCM")
                    left -= len(block)
                    h.update(block)
                    total.update(block)
                require(h.hexdigest() == seg["pcm_sha256"], "Хеш PCM интервала")
            require(
                not proc.stdout.read(1)
                and proc.wait() == 0
                and total.hexdigest() == row["pcm_sha256"],
                "Хеш/длина декодированного PCM",
            )
        finally:
            if proc.poll() is None:
                proc.kill()


def import_delivery(metadata, audio=None, root=RAW, *, require_complete=False):
    root.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(metadata) as z:
        inspect_zip(z)
        meta = {n: z.read(n) for n in METADATA if n in z.namelist()}
    require(set(meta) == set(METADATA), "Неполный комплект метаданных")
    rows, edits = read_catalog(meta)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp) / "batch"
        stage.mkdir()
        (stage / "metadata").mkdir()
        for n, b in meta.items():
            (stage / "metadata" / n).write_bytes(b)
        ids = []
        if audio:
            expected = {r["path"]: r for r in rows.values()}
            with zipfile.ZipFile(audio) as z:
                inspect_zip(z)
                for name in set(meta).intersection(z.namelist()):
                    require(z.read(name) == meta[name], f"Расхождение версии {name}")
                for name in z.namelist():
                    if not name.lower().endswith(".flac"):
                        continue
                    require(name in expected, "Аудиофайл отсутствует в манифесте")
                    r = expected[name]
                    p = stage / name
                    p.parent.mkdir(exist_ok=True)
                    with z.open(name) as src, p.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    decode_checked(p, r, edits[r["call_id"]])
                    ids.append(r["call_id"])
                require(ids, "Архив не содержит заявленных FLAC")
        if require_complete:
            require(
                set(ids) == set(rows),
                f"Неполная партия: отсутствуют {len(set(rows) - set(ids))} файлов",
            )
        receipt = {
            "source": "shevelev",
            "metadata_archive_sha256": sha(metadata),
            "audio_archive_sha256": sha(audio) if audio else None,
            "metadata_sha256": {k: sha(stage / "metadata" / k) for k in sorted(meta)},
            "checked_ids": sorted(ids),
            "catalog_size": len(rows),
        }
        encoded = json.dumps(receipt, sort_keys=True, indent=2).encode()
        (stage / "receipt.json").write_bytes(encoded)
        dest = root / hashlib.sha256(encoded).hexdigest()[:24]
        try:
            stage.rename(dest)
        except OSError as error:
            if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                raise
            require((dest / "receipt.json").read_bytes() == encoded, "Коллизия версии")
            for r in ids:
                require(
                    sha(dest / rows[r]["path"]) == rows[r]["sha256"],
                    "Повреждена существующая поставка",
                )
            for k, h in receipt["metadata_sha256"].items():
                require(
                    sha(dest / "metadata" / k) == h,
                    "Повреждена сохранённая метаинформация",
                )

    return dest


def load_batch(batch):
    receipt = json.loads((batch / "receipt.json").read_bytes())
    meta = {}
    for name, h in receipt["metadata_sha256"].items():
        require(name in METADATA, "Неизвестный тип метаданных")
        p = batch / "metadata" / name
        require(sha(p) == h, "Изменилась версия метаданных")
        meta[name] = p.read_bytes()
    rows, edits = read_catalog(meta)
    return receipt, rows, edits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--audio", type=Path)
    parser.add_argument(
        "--require-complete",
        action="store_true",
        help="Потребовать все основные и контекстные файлы каталога",
    )
    args = parser.parse_args()
    print(
        import_delivery(
            args.metadata, args.audio, require_complete=args.require_complete
        )
    )
