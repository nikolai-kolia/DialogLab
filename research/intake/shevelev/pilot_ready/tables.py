"""Закрытые таблицы S2. Приоритизация относится к копии, не к компетенциям продавца."""

from datetime import datetime
import io
import re
import textwrap
import zipfile
from .review import FIELDS, SCALE, EFFECT, TOPICS, LEVELS
from .clips import require

STAMP = (2026, 12, 25, 0, 0, 0)


def pack(files, stored=()):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, value in sorted(files.items()):
            entry = zipfile.ZipInfo(name, STAMP)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            z.writestr(
                entry,
                value,
                compress_type=zipfile.ZIP_STORED
                if name in stored
                else zipfile.ZIP_DEFLATED,
                compresslevel=7,
            )
    return out.getvalue()


def spans(intervals):
    return "\n".join(
        f"{a / 1000:.2f}–{b / 1000:.2f}".replace(".", ",") for a, b in intervals
    )


def table_data(review, summary, tech):
    base = summary["previous"]
    t = summary["separate_candidate"]
    effect = t["effect"]
    yield (
        "Начать",
        [("Область", 30), ("Что проверить", 70), ("Границы применения", 56)],
        [
            [
                "DialogLab   /   S2",
                "Эта книга предназначена владельцу. Для проверки откройте Review.html.",
                "Ничего из книги не отправлять оценщикам. Оценок и разрешений здесь нет.",
            ],
            [
                "Сейчас",
                "Одна полная Б. Участок 41,00–43,95 с можно отдельно сравнить с A. Запишите неопределённость при сомнении.",
                "Сохраните JSON отдельно. Он не подтверждает семь шагов в Windows QC.",
            ],
            [
                "Основа расчёта",
                f"{base['contacts']} неизменённых копий v2, всего {base['duration_ms'] / 1000:.2f} с. Заглушено {base['masked_ms'] / 1000:.2f} с в {base['masks']} масках.",
                "Все времена в секундах от начала WAV, конец исключён. Б приведена только в сравнении.",
            ],
            [
                "Приоритет",
                "Высокий при возможности раскрытия, при удержании или потере опоры L. Средний при значимой локальной потере или предложении повторно проверить границу.",
                "Это тяжесть ограничения. Обязательные действия задаёт колонка «Когда». Низкий допускает сохранение ограничений.",
            ],
            [
                "Обозначения v2",
                " • ".join(f"{k}  {v}" for k, v in SCALE.items()),
                "Поля K и финал описывают доступность наблюдения. N и U имеют разные причины. Пропуски не нули.",
            ],
            [
                "Граница",
                "Окна в «Вариантах» только для анализа. У T01 сформирован отдельный кандидат. Прежняя защита сохранена.",
                "Ответ продавца выделяется при H с пересечением речи продавца или R от 2 с его речи. Это фильтр обзора, не порог научной значимости.",
            ],
            [
                "Шкала",
                "Исключить искусственную тишину, редакторские вставки и стыки. Не считать ответ или перебивание через разрыв.",
                "Не склеивать окна. У трёх ускоренных публикаций время исключено целиком. Осторожный расчёт также исключает неуверенные места.",
            ],
            [
                "Сценарии",
                "Время рассчитано до измерения. 120 с инструктажа, 120 с на форму, повторы 20 % или целиком самый длинный звонок в слоте.",
                "Слоты условны. Состав и замены не назначены. Хронометраж настоящих экспертов отсутствует.",
            ],
        ],
    )
    yield (
        "Вариант Б",
        [("Проверка", 37), ("A", 19), ("Б", 19), ("Ед.", 15), ("Метод и пределы", 72)],
        [
            [
                "Длительность",
                46.53,
                46.53,
                "с",
                "Одинаковая шкала PCM16 моно 16 кГц, без удаления интервалов.",
            ],
            [
                "Число масок",
                1,
                1,
                "шт.",
                "В A объединены 16 срабатываний. Длина Б задана в отдельной карте.",
            ],
            [
                "Границы",
                "35,05–43,95",
                "35,05–41,00",
                "с",
                "Весь интервал 37,80–38,80 с остаётся закрытым.",
            ],
            [
                "Заглушено",
                effect["before_ms"] / 1000,
                effect["after_ms"] / 1000,
                "с",
                "Правый край изменён только для Б.",
            ],
            [
                "Доля",
                t["old_pct"],
                t["candidate_pct"],
                "%",
                "Сумма объединённых масок / длительность × 100.",
            ],
            [
                "Отсчёты под маской",
                t["samples"]["old_mask_samples"],
                t["samples"]["new_mask_samples"],
                "отсчёты",
                "Ненулевых внутри обеих масок нет.",
            ],
            [
                "Открыто дополнительно",
                None,
                effect["released_signal_ms"] / 1000,
                "с",
                "Возвращён сигнал вместе с наложением и возможными паузами.",
            ],
            [
                "Окна с различимым ответом",
                None,
                effect["heard_windows_ms"] / 1000,
                "с",
                spans(tech["effect"]["heard_response_windows"])
                + "\nПрямая машинная проверка слухом. Точная чистая речь не измерена.",
            ],
            [
                "Пересечение с репликами продавца",
                None,
                effect["seller_turn_ms"] / 1000,
                "с",
                "По ранее размеченным границам, в том числе наложение.",
            ],
            [
                "Оба метода",
                None,
                effect["both_methods_ms"] / 1000,
                "с",
                "Пересечение окон. Не оценка точности или качества ответа.",
            ],
            [
                "Две роли одновременно",
                None,
                effect["two_turns_ms"] / 1000,
                "с",
                "Оценка по интервалам технической версии.",
            ],
            [
                "Строгие окна",
                effect["old_strict_ms"] / 1000,
                effect["new_strict_ms"] / 1000,
                "с",
                "Без зон осторожности. Не пересекать границу пропуска.",
            ],
            [
                "K8 и последняя позиция",
                "P и P",
                "не определено",
                "доступность",
                "Остаются закрытая часть и тихое наложение. Повышение доступности не подтверждено.",
            ],
        ],
    )
    cases = review["contacts"]
    yield (
        "Очередь",
        [
            ("Код", 10),
            ("Риск", 14),
            ("Когда", 25),
            ("Фокус, с", 19),
            ("Действие", 38),
            ("Вопрос при включении", 55),
            ("Причина", 43),
            ("Что отсутствует в A", 66),
            ("Риск из v2", 42),
        ],
        [
            [
                s["code"],
                s["priority"],
                s["owner_phase"],
                spans(s["focus_ms"]),
                s["proposal"],
                s["question"],
                ". ".join(s["priority_basis"]),
                s["v2_loss"],
                s["v2_risk"],
            ]
            for s in cases
        ],
    )
    yield (
        "Наблюдаемость",
        [
            ("Код", 10),
            ("Статус v2", 30),
            *((k, 10) for k in FIELDS),
            ("Ответ продавца, с", 22),
            ("Возражение, с", 21),
            ("Завершение, с", 21),
            ("Доступность роли", 22),
        ],
        [
            [
                s["code"],
                s["profile"],
                *s["v2_obs"],
                "роль не установлена"
                if s["technical_flags"]["seller_uncertain"]
                else spans(s["technical_flags"]["seller_relevant"]),
                spans(s["technical_flags"]["objection"]),
                spans(s["technical_flags"]["finish_or_closing"]),
                s["role_in_copy"],
            ]
            for s in cases
        ],
    )
    yield (
        "Сигнал A",
        [
            ("Код", 10),
            ("Длина, с", 14),
            ("Маски", 12),
            ("Скрыто, с", 14),
            ("Доля, %", 14),
            ("Срабатывания", 16),
            ("Учтены", 12),
            ("С пересечением", 18),
            ("Пар", 10),
            ("Уник. окон", 15),
            ("Пар уник.", 14),
            ("Стыки", 12),
            ("Доступно, с", 16),
            ("Строго, с", 16),
            ("Ускорение", 15),
            ("SHA-256 WAV", 71),
        ],
        [
            [
                s["code"],
                s["duration_ms"] / 1000,
                len(s["masks"]),
                s["masked_ms"] / 1000,
                s["masked_pct"],
                s["history"]["raw_hits"],
                s["history"]["used"]["count"],
                s["history"]["used"]["in_overlap"],
                s["history"]["used"]["overlap_pairs"],
                s["history"]["unique"]["count"],
                s["history"]["unique"]["overlap_pairs"],
                s["technical_flags"]["joins"],
                s["timing_ms"] / 1000,
                s["strict_ms"] / 1000,
                "да" if s["technical_flags"]["speed_excluded"] else "нет",
                s["wav_sha256"],
            ]
            for s in cases
        ],
    )
    yield (
        "Маски A",
        [
            ("Код", 10),
            ("№", 8),
            ("С", 12),
            ("До", 12),
            ("Длина, с", 13),
            ("Тема", 22),
            ("Влияние", 31),
            ("Продавец, с", 16),
            ("Участники, с", 17),
            ("Основания", 38),
            ("Ограничение", 58),
        ],
        [
            [
                m["code"],
                m["number"],
                m["span"][0] / 1000,
                m["span"][1] / 1000,
                m["duration_ms"] / 1000,
                TOPICS[m["topic"]],
                EFFECT[m["effect"]],
                m["seller_ms"] / 1000 if m["seller_ms"] is not None else "неясно",
                m["speech_ms"] / 1000 if m["speech_ms"] is not None else None,
                ", ".join(f"{k} × {v}" for k, v in m["causes"].items()),
                m["why"],
            ]
            for m in review["masks"]
        ],
    )
    yield (
        "Варианты",
        [
            ("Код", 10),
            ("№", 9),
            ("Маска A, с", 20),
            ("Исследовать, с", 21),
            ("Затронуто", 20),
            ("Статус", 32),
            ("Обоснование v2", 70),
        ],
        [
            [
                m["code"],
                m["number"],
                spans([m["span"]]),
                spans([x["span"]]),
                ", ".join(x["potential"]),
                "только отдельная Б"
                if m["code"] == "T01"
                else "оставить"
                if x["status"] == "retain"
                else "только гипотеза",
                x["why"],
            ]
            for m in review["masks"]
            for x in m["prior_options"]
        ],
    )
    yield (
        "Нагрузка",
        [
            ("План v2", 21),
            ("Разговоров", 15),
            ("Бланков", 13),
            ("Условный слот", 19),
            ("Аудио, с", 16),
            ("Расчёт, мин", 18),
            ("Повтор длинного, мин", 26),
            ("Запас базы, с", 17),
        ],
        [
            [
                k,
                p["contacts"],
                p["forms"],
                x["slot"],
                x["audio_ms"] / 1000,
                round(x["central_ms"] / 60000, 3),
                round(x["one_repeat_ms"] / 60000, 3),
                round((1800000 - x["central_ms"]) / 1000, 3),
            ]
            for k, p in summary["plans"].items()
            for x in p["slots"]
        ],
    )


def workbook(review, summary, tech):
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, PatternFill, Font
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    book.properties.creator = "DialogLab"
    book.properties.created = datetime(*STAMP)
    counts = {}
    for title, cols, records in table_data(review, summary, tech):
        sh = book.create_sheet(title)
        sh.sheet_properties.pageSetUpPr.fitToPage = True
        sh.sheet_properties.tabColor = "187C73" if len(records) < 32 else "224A6D"
        sh.sheet_view.showGridLines = False
        sh.freeze_panes = "B2"
        sh.append([a for a, _ in cols])
        for r in records:
            sh.append(r)
        counts[title] = len(records) + 1
        for i, (_, width) in enumerate(cols, 1):
            sh.column_dimensions[get_column_letter(i)].width = width
        for idx, cells in enumerate(sh.rows, 1):
            lines = 1
            for cell, (_, width) in zip(cells, cols):
                v = cell.value
                bg = "18354B" if idx == 1 else ("EEF6F6" if idx % 2 == 0 else "FFFFFF")
                fg = "FFFFFF" if idx == 1 else "173650"
                if v in LEVELS or v in ("L", "P", "E"):
                    bg = {
                        "L": "FDE3DE",
                        "E": "DEF3EA",
                        "P": "FFF1CC",
                        LEVELS[0]: "FDE3DE",
                        LEVELS[1]: "FFF1CC",
                        LEVELS[2]: "DEF3EA",
                    }[v]
                cell.fill = PatternFill("solid", fgColor=bg)
                cell.font = Font(
                    name="Calibri", size=11, color=fg, bold=idx == 1 or cell.column == 1
                )
                cell.alignment = Alignment(
                    wrap_text=True, vertical="center", horizontal="left"
                )
                if isinstance(v, str):
                    require(cell.data_type != "f", "Формула из закрытого входа")
                    lines = max(
                        lines,
                        sum(
                            max(1, len(textwrap.wrap(x, max(5, int(width * 0.84)))))
                            for x in v.splitlines()
                        ),
                    )
            sh.row_dimensions[idx].height = min(
                395, max(40 if idx == 1 else 28, lines * 16 + 12)
            )
        if title not in ("Начать", "Вариант Б"):
            sh.auto_filter.ref = sh.dimensions
        sh.page_setup.orientation = "landscape"
        sh.page_setup.fitToWidth = 1
        sh.page_setup.fitToHeight = 0
        sh.print_title_rows = "1:1"
    output = io.BytesIO()
    book.save(output)
    with zipfile.ZipFile(output) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files["docProps/core.xml"] = re.sub(
        rb"(<dcterms:modified[^>]*>)[^<]+",
        rb"\g<1>2026-12-25T00:00:00Z",
        files["docProps/core.xml"],
    )
    blob = pack(files)
    checked = load_workbook(io.BytesIO(blob), read_only=True)
    require(
        {s.title: s.max_row for s in checked} == counts
        and counts["Маски A"] == 165
        and counts["Варианты"] == 22,
        "Контроль таблиц",
    )
    checked.close()
    return blob
