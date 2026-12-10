"""Закрытая передача одной допущенной копии из рабочего места владельца."""

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
import time
import wave
import zipfile


LIMIT = 256 * 1024**2
FORMAT = "DialogLab-release-1"
IDENTIFIER = r"[A-Za-z0-9_-]{1,100}"
SITE = r"[A-Za-z0-9_-]{1,64}"
HASH = r"[0-9a-f]{64}"
DIGESTS = {
    "source_sha256",
    "media_sha256",
    "manifest_sha256",
    "analysis_sha256",
    "qc_export_sha256",
    "permission_sha256",
    "hosting_sha256",
    "permit_sha256",
}
FIELDS = {
    "format",
    "source",
    "call_id",
    "case_group",
    "contact",
    "duration",
    "qc_revision",
    "experts",
    "deployment",
    "site",
    "expires",
    *DIGESTS,
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def expert_codes(value):
    return (
        isinstance(value, list)
        and 1 <= len(value) <= 100
        and all(matches(r"[A-Za-z0-9_-]{1,32}", x) for x in value)
        and len(set(value)) == len(value)
    )


def check_target(deployment, site):
    require(
        deployment in ("local", "vps") and matches(SITE, site),
        "Нужны режим и код конкретной установки",
    )


def validate_meta(meta, deployment, site):
    check_target(deployment, site)
    require(
        isinstance(meta, dict) and set(meta) == FIELDS and meta["format"] == FORMAT,
        "Неверная схема передачи",
    )
    require(
        meta["deployment"] == deployment and meta["site"] == site,
        "Допуск выдан другой установке",
    )
    require(
        type(meta["expires"]) is int and time.time() < meta["expires"] < 2**53,
        "Истёк или некорректен срок допуска",
    )
    require(expert_codes(meta["experts"]), "Неверный список получателей")
    require(
        meta["source"] in ("shevelev", "fixture")
        and matches(IDENTIFIER, meta["call_id"])
        and matches(IDENTIFIER, meta["case_group"])
        and type(meta["contact"]) is int
        and meta["contact"] > 0
        and type(meta["qc_revision"]) is int
        and meta["qc_revision"] > 0
        and type(meta["duration"]) in (int, float)
        and math.isfinite(meta["duration"])
        and 0 < meta["duration"] <= 3600
        and all(matches(HASH, meta[k]) for k in DIGESTS),
        "Неверная версия или состав записи",
    )
    if meta["source"] == "fixture":
        require(
            deployment == "local"
            and meta["call_id"] == "TECH-01"
            and meta["case_group"] == "TECH-G01"
            and meta["contact"] == 1
            and meta["duration"] == 8
            and meta["media_sha256"] == hashlib.sha256(fixture_wav()).hexdigest(),
            "Ожидается фиксированный технический сигнал для локального режима",
        )


def check_wav(path, duration):
    """Только канонический PCM16: ровно fmt и data, включая проверку остатка файла."""
    size = path.stat().st_size
    require(44 < size <= LIMIT, "Недопустимый размер WAV")
    with path.open("rb") as f:
        header = f.read(44)
    riff, length, kind, fmt, flen, codec, ch, rate, bps, align, bits, data, n = (
        struct.unpack("<4sI4s4sIHHIIHH4sI", header)
    )
    require(
        (riff, kind, fmt, flen, codec, bits, data)
        == (b"RIFF", b"WAVE", b"fmt ", 16, 1, 16, b"data")
        and length == size - 8
        and n == size - 44
        and ch in (1, 2)
        and 0 < rate <= 192000
        and align == ch * 2
        and bps == rate * align
        and n % align == 0,
        "Нужен PCM16 RIFF/WAV без дополнительных блоков и метаданных",
    )
    require(
        abs(n / align - duration * rate) <= 1.00001,
        "Изменена длительность допущенной копии",
    )


def fixture_wav():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(bytes(8 * 8000 * 2))
    return buf.getvalue()


def unpack_release(archive, expected_sha, deployment, site, staging):
    archive, staging = Path(archive), Path(staging)
    require(
        matches(HASH, expected_sha), "Укажите SHA-256 из отдельного доверенного канала"
    )
    require(archive.stat().st_size <= LIMIT + 131072, "Архив слишком большой")
    staging.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = None
    try:
        # Keep the same descriptor for integrity verification and extraction.
        with archive.open("rb") as f:
            require(
                hashlib.file_digest(f, "sha256").hexdigest() == expected_sha,
                "Не совпадает SHA-256 передачи",
            )
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                require(
                    sorted(z.namelist()) == ["release.json", "review.wav"],
                    "Недопустимый состав ZIP",
                )
                require(
                    z.getinfo("release.json").file_size <= 16384
                    and 44 < z.getinfo("review.wav").file_size <= LIMIT,
                    "Недопустимые размеры файлов",
                )
                meta = json.loads(z.read("release.json"))
                validate_meta(meta, deployment, site)
                with tempfile.NamedTemporaryFile(
                    dir=staging, suffix=".wav", delete=False
                ) as out:
                    path = Path(out.name)
                    with z.open("review.wav") as src:
                        shutil.copyfileobj(src, out, length=1024**2)
        require(digest(path) == meta["media_sha256"], "Не совпадает SHA-256 звука")
        check_wav(path, meta["duration"])
        return meta, path
    except BaseException:
        if path is not None:
            path.unlink(missing_ok=True)
        raise


def write_release(output, wav, meta):
    validate_meta(meta, meta["deployment"], meta["site"])
    check_wav(wav, meta["duration"])
    require(digest(wav) == meta["media_sha256"], "Копия изменилась после допуска")
    output = Path(output)
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        path = Path(temp) / "release.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("release.json", encode(meta))
            with wav.open("rb") as src, z.open("review.wav", "w") as dst:
                shutil.copyfileobj(src, dst, length=1024**2)
        checksum = digest(path)
        # Re-read the actual deliverable before publishing; never overwrite another release.
        _, verified = unpack_release(
            path, checksum, meta["deployment"], meta["site"], temp
        )
        verified.unlink()
        os.chmod(path, 0o600)
        os.link(path, output)
    return checksum


def fixture(output, site, experts):
    with tempfile.TemporaryDirectory() as temp:
        wav = Path(temp) / "test.wav"
        wav.write_bytes(fixture_wav())
        meta = {
            key: hashlib.sha256(("TECH-01:" + key).encode()).hexdigest()
            for key in DIGESTS
        }
        meta.update(
            format=FORMAT,
            source="fixture",
            call_id="TECH-01",
            case_group="TECH-G01",
            contact=1,
            duration=8.0,
            qc_revision=1,
            media_sha256=digest(wav),
            experts=experts,
            expires=int(time.time()) + 86400,
            deployment="local",
            site=site,
        )
        return write_release(output, wav, meta)


def evidence_file(evidence, name):
    require(
        isinstance(name, str)
        and Path(name).name == name
        and name not in ("", ".", "..")
        and not any(ch in name for ch in "/\\:"),
        "Неверное имя файла основания",
    )
    path = (evidence / name).resolve(strict=True)
    require(
        path.parent == evidence.resolve()
        and path.is_file()
        and path.stat().st_size > 0,
        "Файл вне папки evidence или пуст",
    )
    return path


def approved_release(result, evidence, permit_path, contact, duration, output):
    """После валидации экспорта QC проверить документы и собрать минимальный комплект."""
    require(
        result["qc_state"] == "expert" and result["expert_clearance"],
        "Отсутствует финальный допуск QC",
    )
    grant = result["expert_clearance"]
    review = evidence_file(evidence, Path(grant["review_wav"]).name)
    doc = evidence_file(evidence, Path(grant["permission_ref"]).name)
    require(
        digest(doc) == grant["permission_sha256"],
        "Изменено основание передачи экспертам",
    )
    permit_bytes = permit_path.read_bytes()
    permit = json.loads(permit_bytes)
    require(
        isinstance(permit, dict)
        and set(permit)
        == {
            "call_id",
            "qc_revision",
            "media_sha256",
            "deployment",
            "site",
            "experts",
            "expires",
            "hosting_file",
            "hosting_sha256",
            "confirmed",
            "reviewer",
        },
        "Неверная схема разрешения на размещение",
    )
    require(
        permit["confirmed"] is True
        and matches(r"[A-Za-z0-9_-]{1,32}", permit["reviewer"])
        and permit["call_id"] == result["call_id"]
        and type(permit["qc_revision"]) is int
        and permit["qc_revision"] == result["base_revision"]
        and permit["media_sha256"] == grant["review_sha256"],
        "Размещение не подтверждено для этой версии",
    )
    require(
        expert_codes(permit["experts"])
        and set(permit["experts"]) <= set(grant["authorized_experts"]),
        "Получатель вне допуска QC",
    )
    host = evidence_file(evidence, permit["hosting_file"])
    require(
        digest(host) == permit["hosting_sha256"]
        and permit["hosting_sha256"]
        not in (
            grant["review_sha256"],
            grant["permission_sha256"],
            grant["source_sha256"],
            hashlib.sha256(permit_bytes).hexdigest(),
        ),
        "Нужно отдельное проверенное основание размещения",
    )
    meta = {
        k: result[k]
        for k in (
            "call_id",
            "case_group",
            "source_sha256",
            "manifest_sha256",
            "analysis_sha256",
        )
    }
    meta.update(
        {
            k: permit[k]
            for k in (
                "qc_revision",
                "media_sha256",
                "deployment",
                "site",
                "experts",
                "expires",
                "hosting_sha256",
            )
        }
    )
    meta.update(
        format=FORMAT,
        source="shevelev",
        contact=contact,
        duration=duration,
        qc_export_sha256=hashlib.sha256(encode(result)).hexdigest(),
        permit_sha256=hashlib.sha256(permit_bytes).hexdigest(),
        permission_sha256=grant["permission_sha256"],
    )
    return write_release(output, review, meta)


def prepare(qc_root, cid, permit_path, output):
    # Only the owner's checkout requires the existing QC reader and the private workspace.
    root = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(root / "research/intake/shevelev/editor"))
    import server as editor
    from intake import load_batch

    registry = json.loads(
        (root / "research/data/shevelev_delivery_receipt.json").read_bytes()
    )
    batch = qc_root / "data/raw/shevelev" / registry["batch"]
    rh = digest(batch / "receipt.json")
    require(rh == registry["intake_receipt_sha256"], "Неверная версия принятой партии")
    receipt, rows, edits = load_batch(batch)
    require(
        cid in receipt["checked_ids"] and rows[cid]["path"].startswith("calls/"),
        "Нужен основной проверенный контакт",
    )
    row = rows[cid]
    group = sorted(
        (
            r
            for r in rows.values()
            if r["case_group"] == row["case_group"] and r["path"].startswith("calls/")
        ),
        key=lambda r: (r["source_ranges_s"][0][0], r["call_id"]),
    )
    contact = [r["call_id"] for r in group].index(cid) + 1
    analysis = qc_root / "data/interim/shevelev" / batch.name / "analysis"
    source, initial = editor.load_source(
        batch, rh, row, edits[cid], analysis_dir=analysis
    )
    checks = json.loads(
        (root / "research/data/shevelev_signal_summary.json").read_bytes()
    )
    require(
        source["analysis_sha256"]
        == next(r["analysis_sha256"] for r in checks if r["call_id"] == cid)
        and digest(batch / row["path"]) == source["sha256"],
        "Изменился исходный файл или принятый анализ",
    )
    work = qc_root / "work"
    db = work / "revisions.sqlite3"
    require(db.is_file(), "Не найдена рабочая база владельца")
    result = editor.make_export(source, editor.Store(db).read(source, initial))
    editor.validate_export(result, source)
    return approved_release(
        result, work / "evidence", permit_path, contact, source["duration_s"], output
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    test = actions.add_parser(
        "fixture", help="Восьмисекундная тишина для локальной технической проверки"
    )
    test.add_argument("--site", required=True)
    test.add_argument("--experts", nargs="+", required=True)
    live = actions.add_parser(
        "prepare", help="Собрать допущенную копию на компьютере владельца"
    )
    live.add_argument("--qc-root", type=Path, required=True)
    live.add_argument("--call", required=True)
    live.add_argument("--permit", type=Path, required=True)
    for sub in (test, live):
        sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "fixture":
            print(fixture(args.output, args.site, args.experts))
        else:
            print(prepare(args.qc_root, args.call, args.permit, args.output))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
        parser.exit(1, f"Ошибка передачи: {e}\n")


if __name__ == "__main__":
    main()
