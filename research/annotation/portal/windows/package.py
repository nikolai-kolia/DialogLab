"""Сборка по списку разрешённых файлов без базы, звука, данных и приглашений."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
PORTAL = HERE.parent
OUT = PORTAL.parents[2] / "private/S2-pilot-ready/delivery/Portal-Local.zip"
RUNTIME = (
    "prepare_review.py",
    "merge_reviews.py",
    "rubric.md",
    "portal/__init__.py",
    "portal/app.py",
    "portal/archive.py",
    "portal/manage.py",
    "portal/science.py",
    "portal/store.py",
    "portal/stand.py",
    "portal/transfer.py",
    "portal/workspace.py",
    "portal/static/index.html",
    "portal/static/app.js",
    "portal/static/style.css",
    "portal/static/tools.js",
    "portal/Dockerfile",
    "portal/Dockerfile.dockerignore",
    "portal/requirements.txt",
    "portal/compose.technical.yaml",
)
BATS = ("start", "stop", "diagnose", "backup", "access")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def content(path, windows=False):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return data.replace(b"\n", b"\r\n") if windows else data


def build():
    files = {}
    source = {}
    for name in RUNTIME:
        blob = content(PORTAL.parent / name)
        files["runtime/" + name] = blob
        source["research/annotation/" + name] = sha(blob)
    for name in (
        "local.ps1",
        "empty.env",
        "README.md",
        "CODEX_DESKTOP.txt",
        *(a + ".bat" for a in BATS),
    ):
        src = HERE / name
        source["research/annotation/portal/windows/" + name] = sha(content(src))
        raw = content(src, True)
        if name.endswith(".bat"):
            if not (
                b"\\WindowsPowerShell\\v1.0\\powershell.exe" in raw
                and b"\x0b" not in raw
                and b" -Action " + src.stem.encode() + b"\r\n" in raw
            ):
                raise ValueError(name)
        if name.endswith(".ps1") and not raw.startswith(b"\xef\xbb\xbf"):
            raise ValueError("Нужна кодировка UTF-8 BOM для PS 5.1")
        if name.endswith((".txt", ".md")):
            raw = b"\xef\xbb\xbf" + raw
        files["START.txt" if name == "README.md" else name] = raw
    files["SOURCE.json"] = json.dumps(
        dict(
            version="S2-pilot-ready/1",
            stage="S2",
            fixture_only=True,
            repository="nikolai-kolia/DialogLab",
            hash_normalization="LF",
            sha256=source,
        ),
        sort_keys=True,
        indent=2,
    ).encode()
    files["SHA256SUMS.txt"] = "".join(
        f"{sha(v)}  {k}\r\n" for k, v in sorted(files.items())
    ).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, value in sorted(files.items()):
            entry = zipfile.ZipInfo(name, (2026, 12, 25, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(
                entry, value, compress_type=zipfile.ZIP_DEFLATED, compresslevel=7
            )
    blob = out.getvalue()
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        if (
            archive.testzip()
            or {n: archive.read(n) for n in archive.namelist()} != files
        ):
            raise ValueError("Повреждён ZIP")
    return blob


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    cfg = ap.parse_args()
    archive = build()
    if not cfg.check and not OUT.exists():
        OUT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with OUT.open("xb") as f:
            f.write(archive)
    if OUT.read_bytes() != archive:
        raise ValueError("Сохранена другая поставка, не перезаписывать")
    print(OUT.name, len(archive), sha(archive))
