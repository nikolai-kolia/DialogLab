"""Автономная сборка закрытых копий SH. Запускать в папке извлечённой части 01."""

import hashlib
import io
import json
import os
import re
import shutil
import stat
import tempfile
import wave
import zipfile
from pathlib import Path

LIMIT = 29 * 2**20
VERSION = "dl-owner-audio-1"
ARCHIVE = "Owner-Audio.zip"
MANIFEST = "owner-parts.json"
# В dl-full-1 после T46 идут контекст и IB.
WAVS = tuple(f"Owner/audio/T{i:02}.wav" for i in range(47))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def local(path):
    require(not path.is_symlink() and not path.is_junction(), "Ссылка " + path.name)
    return path


def inspect_audio(archive, stage=None):
    """Используем только фиксированные имена, без путей из манифеста или ZIP."""
    with zipfile.ZipFile(archive) as source:
        require(sorted(source.namelist()) == list(WAVS), "Неверный состав WAV")
        require(sum(f.file_size for f in source.infolist()) <= 2**31, "Объём WAV")
        for name in WAVS:
            info = source.getinfo(name)
            require(
                info.orig_filename == name
                and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and not info.flag_bits & 1
                and 44 < info.file_size <= 256 * 2**20,
                "Формат " + name,
            )
            # Читаем до конца для проверки CRC. Размер одного WAV ограничен.
            raw = source.read(info)
            with wave.open(io.BytesIO(raw)) as wav:
                require(
                    wav.getnchannels() in (1, 2)
                    and wav.getsampwidth() == 2
                    and wav.getnframes() > 0
                    and wav.getnframes() * 2 * wav.getnchannels() <= len(raw) - 44,
                    "Ожидается PCM16 в " + name,
                )
            if stage:
                (stage / name).write_bytes(raw)


def install(stage, folder, names):
    """Сначала сверяем все существующие файлы. Новые создаём без замены."""
    pending = []
    for name in names:
        dest = local(folder / name)
        if os.path.lexists(dest):
            require(
                dest.is_file() and sha(dest) == sha(stage / name),
                "Отличается " + name + ". Используйте отдельную пустую папку.",
            )
        else:
            pending.append(name)
    for name in pending:
        dest = folder / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            (stage / name).rename(dest)  # Windows отказывает при существующей цели.
        else:
            os.link(stage / name, dest)


def read_block(here, name, expected, target):
    for folder in (here, here.parent):
        path = local(folder / name)
        if path.is_file():
            break
    require(path.is_file(), "Не найден " + name)
    require(path.stat().st_size <= LIMIT, "Размер " + name)
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "Скачайте заново " + name)
    with zipfile.ZipFile(io.BytesIO(raw)) as part:
        require(part.namelist() == ["block.bin"], "Состав " + name)
        info = part.infolist()[0]
        require(
            info.compress_type == zipfile.ZIP_STORED and 0 < info.file_size <= LIMIT,
            "Формат " + name,
        )
        with part.open(info) as stream:
            shutil.copyfileobj(stream, target)


def join(here):
    manifest = local(here / MANIFEST)
    require(manifest.stat().st_size <= 16384, "Размер описи")
    conf = json.loads(manifest.read_bytes())
    parts = conf["parts"]
    require(
        conf["version"] == VERSION
        and isinstance(parts, list)
        and 1 <= len(parts) <= 98
        and all(re.fullmatch("[0-9a-f]{64}", h) for h in [*parts, conf["sha256"]]),
        "Формат описи",
    )
    with tempfile.TemporaryDirectory(dir=here) as temp:
        stage = Path(temp)
        archive = stage / ARCHIVE
        with archive.open("xb") as target:
            for n, expected in enumerate(parts, 2):
                read_block(here, f"Owner-{n:02}.zip", expected, target)
        require(sha(archive) == conf["sha256"], "Не совпала сумма " + ARCHIVE)
        for name in ("Owner", "Owner/audio"):
            directory = local(here / name)
            require(not directory.exists() or directory.is_dir(), "Путь " + name)
        (stage / "Owner/audio").mkdir(parents=True)
        inspect_audio(archive, stage)
        install(stage, here, (*WAVS, ARCHIVE))
    print(ARCHIVE, "SHA-256", conf["sha256"])
    print("Проверены 47 файлов в Owner/audio. Сборка завершена.")


if __name__ == "__main__":
    try:
        join(Path(__file__).resolve().parent)
    except (OSError, ValueError, LookupError, TypeError, RuntimeError,
            EOFError, wave.Error, zipfile.BadZipFile) as error:
        print("Ошибка сборки.", error)
        raise SystemExit(1)
