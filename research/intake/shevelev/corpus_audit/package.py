"""Пакет владельца из закрытого реестра v1, без аудио или транскрипций."""

import argparse
import io
import os
import re
import zipfile
from pathlib import Path

from . import build
from . import verify as v
from .brief import pdf
from .check_zip import ARCHIVE, BOOK, REPORT, allowed, verify
from .core import require
from .flow import PUBLIC_FLOW, check_aggregates, recount
from .workbook import workbook

DEST = v.AREA / "delivery" / "v1"
HERE = Path(__file__).parent
GUIDE = r"""DialogLab   /   S2-corpus-audit   /   Только для владельца
25 декабря 2026 года, версия owner-derived-1, аудит v1

Храните комплект в закрытой папке отдельно от Windows QC. Ничего не импортируйте в редактор или портал. Архив не зашифрован и не предназначен для экспертов. Здесь нет звука, текстов реплик, персональных документов, ответов экспертов и средств выдачи доступа. Есть служебные ID, хеши, временные отметки и описания смысла. Не загружайте их в публичные сервисы.

1. Прочитайте DialogLab-Corpus-v1.pdf. На второй странице четыре приоритетных случая, на третьей карта всех копий, на пятой вопросы владельцу.
2. Откройте DialogLab-Corpus-v1.xlsx в локальном Excel или LibreOffice. На листе «Обзор» есть ссылки на остальные листы. Фильтруйте по коду T. Время в книге отсчитывается от начала соответствующего файла. Числа обозначают секунды.
3. Подробные выводы изложены в report.md, правила расчёта в method.md. Их можно открыть в обычном текстовом редакторе. Ссылки на вложенные документы работают внутри распакованной папки. Прочие пути относятся к корню репозитория. Отправлять файлы обратно и выставлять оценки не требуется.
4. Сейчас нужен только не поступивший DialogLab_S2_Audit.zip либо START.md с относящимися к нему материалами. Оригиналы SH уже есть. Отдельно, если вернётесь к калибровке, проверьте T00 и T01 по действующей инструкции OwnerQC с прослушиванием целиком. Вопросы в книге не заменяют эту проверку.
5. Если решите расширить корпус, сначала нужны условия обработки и происхождение доступных записей Центра. Личных данных и аудио через открытый канал не передавайте.

Машиночитаемые результаты
• v1/registry.json содержит действующие решения машинного аудита. Время в миллисекундах, правая граница исключена. Строки register.csv соответствуют тем же 53 записям. Разделитель CSV внутри v1 — точка с запятой, кодировка UTF-8 с BOM.
• visibility.csv хранит открытые опоры по отдельным полям. Некоторые поля имеют несколько интервалов. Не считайте их как новые контакты. Проверяйте состояние E/P/L/U/N/X.
• masks.csv описывает 164 исходные маски. checks.csv содержит отдельные ориентиры, которые нельзя автоматически применять к WAV. windows.csv различает смысловые интервалы, предельное время наблюдения и строгий вариант. Строка empty=True означает отсутствие интервалов.
• summary.json и flow.csv дают агрегаты. В flow.csv разделитель запятая. Значения времени сохраняют шкалу в мс. Разные фильтры перекрываются.
• receipts.json и evidence/ нужны только для воспроизведения. Первая заметка и следующие уточнения сохранены раздельно. При разночтении приоритет у итогового registry.json. Журналы не удостоверяют человеческого прослушивания. Для полного повтора требуются прежние защищённые материалы в закрытой среде.

Проверка загрузки
Сверьте SHA-256 исходного ZIP по отдельной записи владельца. В PowerShell используйте
Get-FileHash .\DialogLab-Corpus-Results-v1.zip -Algorithm SHA256

Внутри архива есть SHA256SUMS.txt. При установленном Python 3.11+ можно дополнительно запустить проверку содержимого, указав путь к загруженному архиву
py -3 check_zip.py "C:\путь\DialogLab-Corpus-Results-v1.zip"
Скрипт только читает архив и не обращается к сети. Проверка структуры без закрытых исходников не подтверждает интерпретацию звука.
"""


def sums(files):
    return "".join(f"{v.digest(files[k])}  {k}\n" for k in sorted(files)).encode()


def compressed(files):
    require("SHA256SUMS.txt" not in files, "Повтор описи")
    files = {**files, "SHA256SUMS.txt": sums(files)}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in sorted(files):
            require(allowed(name), "Недопустимый файл " + name)
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 25, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            z.writestr(
                info, files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9
            )
    return out.getvalue()


def booklet(path):
    """Сохранить локальные ссылки в ZIP, для остальных файлов дать путь в проекте."""
    local = {
        build.PUBLIC: "v1/summary.json",
        PUBLIC_FLOW: "flow.csv",
        build.PUBLIC.with_suffix(".md"): "report.md",
        HERE / "README.md": "method.md",
    }

    def replace(match):
        title, link = match.groups()
        if link.startswith("https://"):
            return match.group()
        target = (path.parent / link).resolve()
        require(target.is_relative_to(v.ROOT) and target.is_file(), "Нет файла " + link)
        if target in local:
            return f"[{title}]({local[target]})"
        return f"{title} (`{target.relative_to(v.ROOT).as_posix()}`)"

    # Автономный документ всегда заканчивается пустой строкой.
    normalized = path.read_text(encoding="utf-8").rstrip("\n") + "\n\n"
    return re.sub(r"\[([^\]\n]+)\]\(([^)\n]+)\)", replace, normalized).encode()


def files():
    v.verify_inventory(v.EVIDENCE_SHA)
    data = v.read(build.RESULT / "registry.json")
    inputs = build.payload(dict(**data, proofs=v.read(build.RESULT / "receipts.json")))
    build.publish(build.RESULT, inputs, True)
    require(inputs["summary.json"] == build.PUBLIC.read_bytes(), "Не совпала сводка")
    raw = recount(data)
    check_aggregates(data["summary"], raw)
    require(raw == PUBLIC_FLOW.read_bytes(), "Не совпало покрытие")
    docs = {BOOK: workbook(data), REPORT: pdf(data)}
    package_files = {
        **docs,
        "README.txt": GUIDE.replace("\n", "\r\n").encode("utf-8-sig"),
        "check_zip.py": (HERE / "check_zip.py").read_bytes(),
        "method.md": booklet(HERE / "README.md"),
        "report.md": booklet(build.PUBLIC.with_suffix(".md")),
        "flow.csv": raw,
    }
    for key, body in inputs.items():
        package_files["v1/" + key] = body
    inventory = v.AREA / "evidence.sha256.json"
    for name, want in v.read(inventory).items():
        require(allowed("evidence/" + name), "Недопустимый вход")
        body = (v.AREA / name).read_bytes()
        require(v.digest(body) == want, "Наблюдения изменились")
        package_files["evidence/" + name] = body
    package_files["evidence/evidence.sha256.json"] = inventory.read_bytes()
    docs[ARCHIVE] = compressed(package_files)
    verify(docs[ARCHIVE])
    return {**docs, "SHA256SUMS.txt": sums(docs)}


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    opts = cli.parse_args()
    if not opts.check:
        DEST.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    output = files()
    build.publish(DEST, output, opts.check)
    print(output["SHA256SUMS.txt"].decode(), end="")


if __name__ == "__main__":
    main()
