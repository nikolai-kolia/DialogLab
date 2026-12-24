"""Подготовить автономную выдачу Owner-Audio.zip частями до 29 МиБ."""

import hashlib
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

if __package__:
    from . import join_parts as kit
else:
    import join_parts as kit

HERE = Path(__file__).resolve().parent
PRIVATE = HERE.parents[3] / "private"
DELIVERY = PRIVATE / "S2-owner-review/delivery"
RUNTIME = PRIVATE / "S2-QC-delivery/DialogLab_QC_Windows_x64.zip"
RUNTIME_SHA = "03a6074c14ecc1dd6265bc6c520e03ac5727c2f1b177a8a3ea4cd1ee68153a2e"
BLOCK = kit.LIMIT - 512  # Оставляем место для заголовков ZIP.


def add(z, name, data, method=zipfile.ZIP_DEFLATED):
    info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
    info.create_system = 3
    z.writestr(info, data, compress_type=method)


def launcher(first, manifest):
    raw = kit.local(RUNTIME).read_bytes()
    kit.require(hashlib.sha256(raw).hexdigest() == RUNTIME_SHA, "Версия Windows QC")
    with zipfile.ZipFile(first, "x") as z, zipfile.ZipFile(io.BytesIO(raw)) as runtime:
        for name in sorted(runtime.namelist()):
            if name.startswith("runtime/"):
                add(z, name, runtime.read(name))
        add(z, "join_parts.py", (HERE / "join_parts.py").read_bytes())
        bat = (HERE / "Assemble.bat").read_text(encoding="utf-8")
        add(z, "Assemble.bat", bat.replace("\n", "\r\n").encode())
        add(z, kit.MANIFEST, json.dumps(manifest, sort_keys=True).encode())
        add(z, "ASSEMBLE_RU.txt", (
            f"Сохраните Owner-01.zip … Owner-{len(manifest['parts']) + 1:02}.zip "
            "в личной папке. Извлеките только 01 туда же, где находится папка Owner. "
            "Запустите Assemble.bat на Windows x64. Остальные части оставьте рядом "
            "с Assemble.bat или на один уровень выше.\r\n"
            "После проверки появятся Owner-Audio.zip и 47 файлов в Owner/audio. "
            "При несовпадении существующих файлов используйте новую личную папку. "
            "Архивы содержат закрытые данные и не зашифрованы.\r\n"
        ).encode("utf-8-sig"))


def split(folder):
    folder = kit.local(folder)
    archive = kit.local(folder / kit.ARCHIVE)
    digest = kit.sha(archive)
    kit.inspect_audio(archive)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp)
        parts = {}
        check = hashlib.sha256()
        with archive.open("rb") as stream:
            while block := stream.read(BLOCK):
                kit.require(len(parts) < 98, "Слишком много частей")
                name = f"Owner-{len(parts) + 2:02}.zip"
                with zipfile.ZipFile(stage / name, "x") as z:
                    add(z, "block.bin", block, zipfile.ZIP_STORED)
                check.update(block)
                parts[name] = kit.sha(stage / name)
        kit.require(check.hexdigest() == digest, "Архив изменился во время сборки")
        first = "Owner-01.zip"
        manifest = {"version": kit.VERSION, "sha256": digest, "parts": list(parts.values())}
        launcher(stage / first, manifest)
        parts[first] = kit.sha(stage / first)
        for name in parts:
            kit.require((stage / name).stat().st_size <= kit.LIMIT, "Размер " + name)
        kit.require(
            all(f.name in parts for f in folder.glob("Owner-[0-9][0-9].zip")),
            "В папке остались части другой версии",
        )
        kit.install(stage, folder, parts)
    for name in sorted(parts):
        print(name, (folder / name).stat().st_size, parts[name])
    return parts


if __name__ == "__main__":
    os.umask(0o077)
    split(DELIVERY)
