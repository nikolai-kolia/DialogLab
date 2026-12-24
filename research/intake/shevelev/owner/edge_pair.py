"""Две неизменные копии из закрытой выдачи Owner для личной проверки на Windows."""

import argparse
import hashlib
import io
import json
import os
import sys
import tempfile
import wave
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from research.annotation.portal import transfer
from research.intake.shevelev.owner import parts
from research.intake.shevelev.owner.join_parts import install, local, require, sha

SOURCE = ROOT / "private/S2-owner-review"
AREA = ROOT / "private/S2-edges"
ARCHIVE = "Owner-T00-T01.zip"
CODES = ("T00", "T01")
# Контрольные суммы из reports/stages/S2-owner-review.md.
LOCK = "425910d32454e8c31eca203fac7b2e768a14010edbce3ec07d644099e44edc44"
PINS = {
    "Report.html": "5724b102e38638f384f4d38fca934241415abd5b12b3d74647a3966de83f4aaf",
    "Owner-Audio.zip": "6abdb71e855410a200d8e2d6599dbae42a0445a0fd7583b034fd40ef5728560f",
    "Owner-Review.zip": "da15a5075fc68f9282b535a085b0d823c0f5af4b2165f3414ffd99dd7ee9016f",
    "records.json": "f822cd33e1a3e7feb8c8adc7f689438947e41743a93af88e3e9a7f4a135107c0",
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_verified(path, expected):
    raw = local(path).read_bytes()
    require(digest(raw) == expected, "Не совпала сумма " + path.name)
    return raw


def check_record(code, folder, report, record, wav):
    """Сверить версию, привязку и шкалу. Отобрать только технические поля."""
    r = json.loads(record)
    end = r["bounds"][-1][1]
    require(
        r["code"] == code
        and r["kind"] == "calls"
        and r["parent"] == LOCK
        and r["version"] == "owner-derived-1"
        and r["status"] == "pending"
        and r["released"] is False
        and r["confirmations"] == [],
        "Ожидается исходный черновик Owner " + code,
    )
    require(
        report["records"][code]
        == {
            "id": r["id"],
            "wav": r["wav_sha256"],
            "flac": r["media"]["sha256"],
            "end": end,
        }
        and digest(wav) == r["wav_sha256"],
        "Несоответствие Report.html, WAV или записи " + code,
    )
    entries = [item for item in report["queue"] if item["code"] == code]
    masks = [[e["a"], e["b"]] for e in entries if e["kind"] == "masks"]
    require(masks == r["masks"], "Расхождение масок " + code)
    candidate = local(folder / "candidate.wav")
    require(wav == candidate.read_bytes(), "Отличается candidate.wav " + code)
    transfer.check_wav(candidate, end / 1000)
    with wave.open(io.BytesIO(wav)) as src:
        require(
            (
                src.getnchannels(),
                src.getsampwidth(),
                src.getframerate(),
                src.getnframes(),
            )
            == (1, 2, 16000, 16 * end),
            "Неверная шкала " + code,
        )
        prev = 0
        for a, b in masks:
            require(prev <= a < b <= end, "Границы масок " + code)
            src.setpos(16 * a)
            require(
                src.readframes(16 * (b - a)) == bytes(32 * (b - a)),
                "Не обнулена маска " + code,
            )
            prev = b
    return {
        "file": code + ".wav",
        "call_id": r["id"],
        "case_group": r["group"],
        "duration_ms": end,
        "parts_ms": r["bounds"],
        "masks_ms": masks,
        "masked_ms": sum(b - a for a, b in masks),
        "priority_ms": [[e["a"], e["b"]] for e in entries if e["kind"] == "priority"],
        "wav_bytes": len(wav),
        "wav_sha256": r["wav_sha256"],
        "record_sha256": digest(record),
        "qc_source_flac_sha256": r["sha"][0],
        "report_flac_sha256": r["media"]["sha256"],
    }


def collect():
    delivery = SOURCE / "delivery"
    results = SOURCE / "results"
    index = json.loads(
        read_verified(results / "summary/records.json", PINS["records.json"])
    )
    html = read_verified(delivery / "Report.html", PINS["Report.html"])
    report, _ = json.JSONDecoder().raw_decode(
        html.split(b"const data = ", 1)[1].decode()
    )
    for name in ("Owner-Review.zip", "Owner-Audio.zip"):
        require(sha(local(delivery / name)) == PINS[name], "Изменён " + name)
    records, files = {}, {}
    with (
        zipfile.ZipFile(delivery / "Owner-Review.zip") as kit,
        zipfile.ZipFile(delivery / "Owner-Audio.zip") as audio,
    ):
        require(kit.read("Owner/Report.html") == html, "Другая версия HTML в Owner")
        for code in CODES:
            folder = results / code
            done = json.loads(read_verified(folder / "done.json", index[code]))
            record = read_verified(folder / "record.json", done["record.json"])
            require(
                kit.read(f"Owner/records/{code}.json") == record,
                "В OwnerQC другой черновик " + code,
            )
            wav = audio.read(f"Owner/audio/{code}.wav")
            require(digest(wav) == done["candidate.wav"], "Ошибка квитанции " + code)
            records[code] = check_record(code, folder, report, record, wav)
            files[code + ".wav"] = wav
    mask_map = {
        "purpose": "Только личная проверка владельцем. Допуска нет.",
        "version": "owner-derived-1",
        "dl_full_1_lock": LOCK,
        "source_sha256": PINS,
        "format": "WAV PCM16 mono 16000 Hz",
        "intervals": "Миллисекунды от начала файла [начало, конец). Части монтажа нумеруются с 1.",
        "rule": "Маски исключить из измерений. Не считать их паузами или перебиваниями. Не объединять речь через маски или границы монтажа.",
        "records": records,
    }
    files["MASKS.json"] = (
        json.dumps(mask_map, ensure_ascii=False, indent=2) + "\n"
    ).encode()
    files["WINDOWS.txt"] = windows(records).replace("\n", "\r\n").encode("utf-8-sig")
    files["SHA256SUMS.txt"] = "".join(
        f"{digest(raw)}  {name}\n" for name, raw in sorted(files.items())
    ).encode()
    return files


def windows(records):
    lines = []
    for r in records.values():
        spans = ", ".join(f"{a / 1000:.3f}–{b / 1000:.3f}" for a, b in r["masks_ms"])
        lines.append(
            f"{r['file']}   {r['call_id']}   {r['duration_ms'] / 1000:.3f} с   Маски, с   {spans}"
        )
    table = "\n".join(lines)
    return rf"""DialogLab · Windows x64 · Проверка двух копий owner-derived-1

Только для владельца. ZIP не зашифрован. Храните его и извлечённые файлы в личной
защищённой папке вне синхронизации, отдельно от QC. Не отправляйте экспертам
и не загружайте на портал. Копии могут содержать узнаваемый голос и другие
идентификаторы. В этом комплекте нет допуска или подтверждений.

1. Сверьте SHA-256

В PowerShell из папки с архивом получите его хеш и сравните с контрольной
суммой из доверенного сообщения о выдаче. При несовпадении остановитесь.

(Get-FileHash -Algorithm SHA256 .\Owner-T00-T01.zip).Hash.ToLowerInvariant()

Выберите «Извлечь все» в новую пустую папку. Из неё запустите в PowerShell
весь следующий блок. Должны появиться четыре строки OK.

Get-Content .\SHA256SUMS.txt | ForEach-Object {{
    $expected, $name = $_ -split '  ', 2
    $sum = (Get-FileHash -LiteralPath $name -Algorithm SHA256 -ErrorAction Stop).Hash
    if ($sum -ne $expected) {{ throw "SHA-256 $name" }}
    "OK $name"
}}

2. Прослушайте оба WAV целиком

{table}

В MASKS.json указаны части монтажа parts_ms и все заглушённые участки masks_ms.
Приоритетные участки priority_ms уже входят в masks_ms. Время в карте дано
в миллисекундах от начала файла, правая граница исключена. Нули масок нельзя
считать паузами или перебиваниями. Не измеряйте переход через маску или склейку.

Откройте прежний Report.html из Owner-Review.zip. В разделе «Подключить исходную
речь или полные копии» выберите T00.wav и T01.wav. Проверьте, что приняты оба.
Для сравнения подключите T00.flac и T01.flac из audio выдачи dl-full-1.
У этих FLAC в карте указан report_flac_sha256. У исходников Windows QC другой
хеш qc_source_flac_sha256. В разделе «Все записи» переключайте «Копия» и
«Исходная речь». Прослушайте обе стороны, все края, повторы и соседние фразы.
Проверьте, не раскрылись ли сведения и сохранился ли смысл. При сомнении
остановите допуск, запишите код и время без цитат. Изменённый WAV потребует
нового хеша и повторной проверки. Флаги редактора сами WAV не меняют.

3. Сверьте ревизию в отдельной установке Windows QC

Если черновики Owner уже загружены, откройте launcher.bat в той же установке.
При первой установке сохраните старую историю и подготовьте отдельную чистую
копию S2-QC с восстановленной data по START_RU.txt. Закройте редактор.
Извлеките туда только Owner-Review.zip по Owner\WINDOWS.md. Рядом с launcher.bat
запустите .\OwnerQC.bat --check и при успехе один раз .\OwnerQC.bat без параметров.
Затем используйте launcher.bat. Не извлекайте эту пару WAV в установку QC.
Начальная ревизия 1 для 47 SH содержит черновики без ручных подтверждений.

Выберите ID из таблицы, сверьте исходную речь в редакторе и сохраните версию.
В «Ручном контроле» лично проверяйте на одной ревизии по порядку роли, текст,
границы и монтаж, персональные данные и техническую разметку. Смена ревизии
требует повторной проверки. Остановиться можно на любом достигнутом шаге.

Только после полной проверки и собственного решения о достаточности обработки
для шага 6 вручную скопируйте соответствующий WAV в work\evidence этой же
установки, сохранив прежние файлы. Из её корня сверьте хеш с wav_sha256
в MASKS.json, подставляя нужное имя файла.

(Get-FileHash -Algorithm SHA256 .\work\evidence\T00.wav).Hash.ToLowerInvariant()

В «Подготовлена обезличенная версия» укажите только имя WAV без пути и опишите
проверенное. Шаг 7 требует отдельного основания прав и кодов конкретных получателей.
Для размещения потребуются отдельное основание, установка и сроки доступа
и хранения. При отсутствии этих условий выдача остаётся закрытой.
После сохранения используйте backup.bat, затем для закрытого возврата return.bat.
Перетащите полученный ZIP из work\return на verify.bat. Не добавляйте в него WAV.
"""


def package(files):
    """Фиксированные заголовки и хранение без сжатия для повторяемости ZIP."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, raw in sorted(files.items()):
            parts.add(archive, name, raw, zipfile.ZIP_STORED)
    with zipfile.ZipFile(buf) as archive:
        require(
            archive.namelist() == sorted(files)
            and all(archive.read(k) == v for k, v in files.items()),
            "Ошибка повторного чтения ZIP",
        )
    return buf.getvalue()


def run(check=False):
    files = collect()
    raw = package(files)
    folder = local(local(AREA) / "delivery")
    if not check:
        folder.mkdir(parents=True, exist_ok=True)
        stage = local(AREA / "pair-test")
        stage.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=stage) as tmp:
            (Path(tmp) / ARCHIVE).write_bytes(raw)
            install(Path(tmp), folder, [ARCHIVE])
    require(local(folder / ARCHIVE).read_bytes() == raw, "Отличается " + ARCHIVE)
    for name, data in [*files.items(), (ARCHIVE, raw)]:
        print(name, len(data), digest(data))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="только проверить готовый ZIP"
    )
    try:
        run(parser.parse_args().check)
    except (
        OSError,
        ValueError,
        LookupError,
        TypeError,
        wave.Error,
        zipfile.BadZipFile,
    ) as e:
        raise SystemExit(f"Проверка остановлена. {e}") from None
