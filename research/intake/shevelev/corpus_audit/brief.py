"""Краткий отчёт для владельца. Идентификаторы T и интервалы не нужны экспертам."""

import io
from pathlib import Path

from . import core as c
from .workbook import BG, BLUE, GREEN, GREY, INK, NAVY, PALETTE, RED, TEAL


def fmt(n, d=2):
    return f"{n:,.{d}f}".replace(",", " ").replace(".", ",")


def pdf(data):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas

    for style, file in (("DL", "Regular"), ("BL", "Bold")):
        pdfmetrics.registerFont(
            TTFont(
                style,
                str(
                    Path("/usr/share/fonts/truetype/open-sans") / f"OpenSans-{file}.ttf"
                ),
            )
        )
    buf = io.BytesIO()
    p = Canvas(buf, pagesize=A4, invariant=1, pageCompression=1)
    p.setTitle("DialogLab  •  Аудит корпуса S2")
    p.setAuthor("DialogLab")
    w, h = A4
    x = 38
    width = w - 2 * x
    s = data["summary"]
    rows = data["records"][:47]
    by = {r["code"]: r for r in rows}
    pop = s["sh"]
    sel = s["selection"]
    c.require(
        s["version"] == c.VERSION
        and (
            len(rows),
            sel["contact"]["main"],
            sel["visible_finish"]["main"],
            s["released"],
        )
        == (47, 20, 14, 0),
        "Обновите выводы для новой версии",
    )

    def rect(a, t, b, height, fill):
        p.setFillColor(HexColor(fill))
        p.rect(a, h - t - height, b, height, stroke=0, fill=1)

    def text(a, t, string, size=10, color=INK, bold=False, align="left", limit=None):
        string = str(string)
        font = "BL" if bold else "DL"
        tw = pdfmetrics.stringWidth(string, font, size)
        if limit is not None:
            c.require(tw <= limit + 0.5, "Ширина подписи " + string)
        offset = {"left": 0, "center": tw / 2, "right": tw}[align]
        c.require(
            0 <= a - offset and a - offset + tw <= w + 1 and 0 <= t < h - 5,
            "Границы текста " + string,
        )
        p.setFont(font, size)
        p.setFillColor(HexColor(color))
        p.drawString(a - offset, h - t, string)

    def para(t, body, a=x, b=width, size=10, lo=14, color=INK, bold=False, lines=5):
        words = simpleSplit(body, "BL" if bold else "DL", size, b)
        c.require(len(words) <= lines, str(len(words)) + " строк " + body)
        for line in words:
            text(a, t, line, size, color, bold, limit=b)
            t += lo
        return t

    def label(t, title):
        text(x, t, title, 12.5, NAVY, True, limit=width)

    def page(i, title, dek):
        if i != 1:
            p.showPage()
        p.bookmarkPage(str(i))
        p.addOutlineEntry(title, str(i))
        rect(x, 29, 18, 4, TEAL)
        text(x + 26, 35, "DialogLab    /    S2    /    АУДИТ КОРПУСА", 9, TEAL, True)
        text(w - x, 35, "25.12.2026     •     ДЛЯ ВЛАДЕЛЬЦА", 8.5, GREY, True, "right")
        text(x, 75, title, 23, NAVY, True, limit=width)
        para(99, dek, size=10.4, lo=14, color=GREY, lines=2)
        rect(x, 797, width, 1, "#DAE3EA")
        text(
            x,
            815,
            "Машинная проверка    •    owner-derived-1    •    Не передавать экспертам",
            8.3,
            GREY,
        )
        text(w - x, 815, f"{i}   /   5", 9, TEAL, True, "right")

    def block(t, title, right, body, height=70, red=False):
        fg = RED if red else GREEN
        rect(x, t, width, height, "#FFF1F0" if red else "#ECF6F5")
        rect(x, t, 3, height, fg)
        text(x + 13, t + 20, title, 11, fg, True, limit=width - 155)
        text(w - x - 12, t + 20, right, 9, fg, True, "right", limit=130)
        para(
            t + 39, body, x + 13, width - 25, 9.7, 13, lines=int((height - 34) / 13) + 1
        )

    def grid(t, cols, table, rs=22, size=9.5):
        for i, vals in enumerate(table):
            rect(x, t, width, rs, NAVY if not i else BG if i % 2 else "#FFFFFF")
            a = x
            for j, (b, val) in enumerate(zip(cols, vals, strict=True)):
                text(
                    a + (8 if j == 0 else b / 2),
                    t + rs * 0.5 + size * 0.35,
                    val,
                    size,
                    "#FFFFFF" if not i else INK,
                    not i or not j,
                    "left" if not j else "center",
                    limit=b - (10 if not j else 4),
                )
                a += b
            t += rs
        return t

    page(
        1,
        "Пригодность разговоров для ВКР",
        "Проверена конкретная версия из 47 копий. Для двух основных групп полезно различать разбор хода контакта и наблюдение отдельных действий продавца.",
    )
    for i, (n, title) in enumerate(
        [
            (47, "копий проверено"),
            (20, "для разбора контакта"),
            (14, "с ясным финалом"),
            (0, "допусков к выдаче"),
        ]
    ):
        pos = x + i * (width + 8) / 4
        b = (width - 24) / 4
        rect(pos, 137, b, 69, NAVY if i == 1 else BG)
        text(pos + 10, 172, n, 24, "#FFFFFF" if i == 1 else NAVY, True)
        text(
            pos + 10, 192, title, 8.7, "#DBFAF1" if i == 1 else GREY, True, limit=b - 15
        )
    label(239, "Состав проверенной выборки")
    arr = [["Слой", "Копий", "Эпизодов", "Контакт", "Аспекты", "Прочие", "Маски, %"]]
    for g, name in (
        ("sell", "Автор продаёт"),
        ("probe", "Проверка продавца"),
        ("main", "Две группы вместе"),
        ("reserve", "Резерв"),
        ("total", "Все копии"),
    ):
        z = pop[g]
        selection = z["selection"]
        arr.append(
            [
                name,
                z["contacts"],
                z["episodes"],
                selection["contact"],
                selection["part"],
                selection.get("hold", 0) + selection.get("service", 0),
                fmt(100 * z["blocked_ms"] / z["duration_ms"], 1),
            ]
        )
    grid(253, [139, 55, 72, 65, 65, 58, width - 454], arr, 24, 9.2)
    para(
        415,
        "Прочие включают два служебных соединения в первой группе и два случая с неясной ролью в резерве. Маски приведены как доля суммарной длительности. Резерв не входит в две основные группы.",
        size=9.3,
        color=GREY,
        lines=3,
    )
    label(469, "Что можно заключить")
    para(
        491,
        "Для 36 из 38 записей двух основных групп различимы продающая сторона и отдельные ситуации. Из них 20 позволяют проследить предложение и отклик хотя бы до частично доступного завершения. У шести из этих 20 последняя позиция видна лишь отчасти.",
        lines=4,
    )
    para(
        552,
        "Только в пяти из 20 есть открытый обмен для начала, завершения и финальной позиции одновременно. Из них только в калибровочном T00 есть опоры сразу для всех восьми компетенций. Условие «видно всё» исключило бы почти весь материал.",
        lines=4,
    )
    block(
        610,
        "Ни один контакт пока нельзя передавать",
        "Человеческий QC",
        "Прослушивание выполнено моделью. Подтверждений этой версии в поставке нет. Вопросы доступа к конкретной записи и месту хранения требуют отдельного решения. Экспертных бланков нет.",
        84,
        True,
    )
    para(
        723,
        "Отдельно учтены справочный T47 и пять технических пар InfoBay. Записей Центра звонков и продаж в доступном комплекте нет. Для сверки требований не хватает DialogLab_S2_Audit.zip с START.md.",
        size=9.7,
        lo=14,
        color=GREY,
        lines=4,
    )

    page(
        2,
        "Четыре записи с большими масками",
        "Полосы показывают время от начала до конца каждого файла. Зелёный участок открыт, светло-красный закрыт. У каждой строки собственный масштаб.",
    )
    info = [
        (
            "T35",
            "Поиск контакта",
            "Запрашивают связь с руководителем. В исходнике нет разговора с ним по существу. Возврат номера и имени ничего не даст для разбора условий.",
        ),
        (
            "T34",
            "Адресат занят",
            "Короткая просьба соединить и сообщение о занятости. Самостоятельного обмена об услуге нет даже в исходнике.",
        ),
        (
            "T33",
            "Только организация перезвона",
            "В 32,40–42,10 с слышно обсуждение времени. Целыми остались 2 из 7 реплик A. Краткое название услуги в 30,85–32,33 с не заменит обсуждения предложения.",
        ),
        (
            "T40",
            "Обмен о поставках сохранился",
            "В 32,40–54,90 с различимы вопрос о текущем поставщике и реакция A. Целыми остались 12 из 28 реплик A. Закрыто намерение связаться в 97,03–106,42 с. Прощание его не восстанавливает.",
        ),
    ]
    for i, (code, title, body) in enumerate(info):
        t = 150 + i * 116
        r = by[code]
        dur = r["duration_ms"]
        pct = r["muted_pct"]
        text(x, t, code, 12, TEAL, True)
        text(x + 44, t, title, 11.3, NAVY, True)
        text(
            w - x,
            t,
            fmt(r["muted_ms"] / 1000)
            + " из "
            + fmt(dur / 1000)
            + " с    •    "
            + fmt(pct)
            + " %",
            9.6,
            RED,
            True,
            "right",
        )
        rect(x, t + 13, width, 12, TEAL)
        for mask in r["masks"]:
            a, b = mask["span"]
            rect(x + width * a / dur, t + 13, width * (b - a) / dur, 12, "#F3B1A8")
        para(t + 45, body, size=10.1, lines=4)
    block(
        603,
        "Сохранить порядок и границы контактов",
        "Два эпизода",
        "В первом эпизоде за T35 следуют T34 и T33. Во втором за T40 следует T39. Слова из последующего соединения не заполняют пропуски в предыдущем. Внутри эпизода контакты зависимы.",
        86,
    )
    para(
        719,
        "Все четыре файла происходят из двух выпусков с одним продавцом. Исключение по доле тишины меняло бы состав этой группы особенно сильно. Время под маской нельзя измерять как естественную паузу.",
        size=10,
        lines=4,
    )

    page(
        3,
        "Какие действия можно рассмотреть",
        "Каждая буква описывает доступность наблюдения, без выставления баллов. «Ф» обозначает различимость финальной позиции. Факт сделки неизвестен.",
    )
    legend = {
        "E": "открытый обмен",
        "P": "только часть",
        "L": "потеря под маской",
        "U": "мало исходных данных",
        "N": "повод не выделен",
        "X": "нет обмена о продаже",
    }
    for i, (k, name) in enumerate(legend.items()):
        a = x + (i % 3) * 173
        t = 128 + 18 * (i // 3)
        bg, fg = PALETTE[k]
        rect(a, t, 15, 15, bg)
        text(a + 7.5, t + 11, k, 8.5, fg, True, "center")
        text(a + 20, t + 11, name, 8.5, GREY)

    def line(t, vals, fill=BG, header=False):
        rect(x, t, width, 11.8, fill)
        a = x
        for i, (b, val) in enumerate(
            zip([42, 51, 46, 87] + [32.6] * 9, vals, strict=True)
        ):
            fg = "#FFFFFF" if header else INK
            if i >= 4 and not header:
                bg, fg = PALETTE[val]
                rect(a + 0.5, t + 0.3, b - 1, 11.1, bg)
            text(
                a + b / 2,
                t + 8.8,
                val,
                8,
                fg,
                header or i == 0 or i >= 4,
                "center",
                limit=b - 1,
            )
            a += b

    t = 171
    line(t, ["Код", "Слой", "Голос", "Разбор", *c.FIELDS[:-1], "Ф"], NAVY, True)
    t += 13
    for k, g in enumerate(["sell", "probe", "reserve"]):
        if k:
            t += 3
        for i, r in enumerate(z for z in rows if z["layer"] == g):
            group = {"sell": "Продажа", "probe": "Проверка", "reserve": "Резерв"}[g]
            level = {
                "contact": "Контакт",
                "service": "Служебное",
                "part": "Аспекты",
                "hold": "Отложить",
            }[r["level"]]
            line(
                t,
                [r["code"], group, r["seller"] or "?", level, *r["obs"]],
                BG if i % 2 == 0 else "#FFFFFF",
            )
            t += 11.9
    para(
        764,
        "Голос продавца указан только внутри записи. «?» означает, что по копии сторону выбрать нельзя. T04 и T05 остаются под дополнительным запретом независимо от числа опор.",
        size=8.5,
        lo=11,
        color=GREY,
        lines=2,
    )

    page(
        4,
        "Почему группы нельзя ранжировать",
        "Одинаковое число контактов ещё не делает условия сопоставимыми. Для анализа каждой компетенции нужен собственный перечень наблюдений и связанных эпизодов.",
    )
    arr = [
        [
            "Открытая опора E",
            "Автор / 22",
            "Проверка / 16",
            "Обе / 38",
            "Эпизоды",
            "Связи¹",
            "Из 20²",
        ]
    ]
    for i, key in enumerate(c.FIELDS):
        bu = s["by_unit"]["main"][key]
        arr.append(
            [
                ("K" + str(i + 1) + "   " if i != 8 else "") + c.TITLES[i],
                *[s["visibility"][g][key]["E"] for g in ("sell", "probe", "main")],
                bu["episodes"],
                bu["publications"],
                s["visibility_contact"]["main"][key]["E"],
            ]
        )
    grid(135, [156, 70, 83, 56, 57, 51, width - 473], arr, 21, 8.8)
    para(
        365,
        "¹ Число компонент по известным связям с учётом публикаций.  ² Столбец «Из 20» ограничен контактами для разбора хода разговора. Резерв в таблицу не входит.",
        size=9.2,
        lo=13,
        color=GREY,
        lines=2,
    )
    label(417, "Сколько групп остаётся при учёте зависимостей")
    labels = [
        ("Эпизоды", "episode"),
        ("С учётом кампании", "with_campaign"),
        ("Добавлен продавец", "known_seller"),
        ("Добавлен выпуск", "with_video"),
        ("Общий покупатель возможен", "possible_shared_buyer"),
    ]
    for i, (name, key) in enumerate(labels):
        y = 443 + i * 21
        values = s["risks"]["components"][key]
        text(x, y, name, 9, INK, False)
        rect(x + 158, y - 8, 238, 8, "#E5ECF2")
        rect(x + 158, y - 8, 238 * len(values) / 42, 8, TEAL if i < 4 else BLUE)
        text(x + 411, y, len(values), 9.5, NAVY, True)
        text(w - x, y, "макс. " + str(values[0]), 8.6, GREY, False, "right")
    para(
        557,
        "Расчёт по всем 47 копиям. Последняя строка проверяет гипотезу, что покупатель общий для всех 16 проверок и связан с продавцом первой группы. Тогда обе основные группы попадают в одну компоненту. Истинная независимость неизвестна.",
        size=9.6,
        lo=13,
        lines=4,
    )
    block(
        620,
        "У двух групп нет общей отрасли по каталогу",
        "Риск смешения",
        "Все 22 звонка автора как продавца исходящие. У консультантов 15 входящих и один обратный звонок. Совпадающих сочетаний отрасли и направления нет. Разница в частоте доступных возражений ничего не говорит об уровне навыка.",
        90,
        True,
    )
    para(
        738,
        "Описывать слои отдельно. Для сравнения нужны новые продавцы, общие ситуации и направления, последовательный отбор без фильтра по итогу и независимые оценки. Защищённого теста нет.",
        size=9.8,
        lo=14,
        lines=4,
    )

    page(
        5,
        "Что действительно нужно от владельца",
        "Повторно слушать все 47 записей ради этого аудита не требуется. Выдача экспертам остаётся отдельной процедурой с проверкой полных копий и прав.",
    )
    block(
        132,
        "Сначала сверить комплект задания",
        "Один архив",
        "В доступных вложениях нет DialogLab_S2_Audit.zip. Для проверки дополнительных требований нужен только этот архив либо START.md вместе с его материалами. Повторно передавать исходное аудио не нужно.",
        90,
        True,
    )
    label(253, "Только если готовится калибровочная пара")
    for i, (code, range_, question) in enumerate(
        (
            (
                "T00",
                "54,91–66,42 с",
                "Позволяет ли сочетание сведений узнать точку или обслуживаемый объект? Смысл финала слышен без раскрытия имени и адреса.",
            ),
            (
                "T01",
                "33,43–34,98 с",
                "Различима ли привязка к месту под вторым голосом? Даже с последующим прощанием часть последней реакции скрыта.",
            ),
        )
    ):
        t = 280 + i * 57
        text(x, t, code, 11, TEAL, True)
        text(x, t + 16, range_, 9, BLUE)
        para(t, question, a=x + 105, b=width - 105, size=10, lo=14, lines=3)
    para(
        394,
        "Проверить оба WAV целиком в OwnerQC, включая края. При сомнении не выдавать. Если понадобятся записи Центра, нужно основание именно на разрешённые операции. Запросы третьим лицам не направлены.",
        size=9.6,
        lo=13,
        lines=4,
    )
    label(458, "Что уже локализовано")
    para(
        482,
        "T04. В 16,40–18,55 с после перевода слышна часть названия подразделения. T05. Совет автора продолжается после 114,45 с. Исключить 109,70–115,10 с из анализа. Для обеих копий нужна отдельная проверенная редакция до любого независимого предъявления.",
        lines=4,
    )
    para(
        547,
        "Для уточнения финалов сначала рассмотреть T30 около 148,07–154,06 с и T41 около 153,85–159,70 с. Это ориентиры в закрытых оригиналах после обращений по имени. Открывать границы автоматически нельзя.",
        lines=4,
    )
    block(
        610,
        "Как получен результат",
        "Контроль версии",
        "Модель прослушала целиком 47 WAV и справочный T47, выборочно обе дорожки пяти пар InfoBay. Для каждой маски проверен исходник. Все 48 FLAC декодированы заново. По 67 324 960 отсчётам копий нет расхождений с правилами заглушения.",
        92,
    )
    para(
        729,
        "Результаты и ориентиры приведены в книге и JSON. Базовая ревизия "
        + s["base"][:12]
        + ". Машинные наблюдения сохранены с контрольными суммами. При смене копии, ролей или масок нужна новая проверка. Ничего не передавалось экспертам.",
        size=9.4,
        color=GREY,
        lo=13,
        lines=4,
    )
    p.save()
    return buf.getvalue()
