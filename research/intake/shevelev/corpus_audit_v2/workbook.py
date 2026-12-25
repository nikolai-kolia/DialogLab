"""Книга для локального просмотра. Нет макросов, внешних ссылок и полей выдачи."""

import datetime
import io
import textwrap

from .plans import VERSION
from .tables import sheet_data

NAVY = "#122E42"
INK = "#1E394A"
GRAY = "#53697A"
TEAL = "#086D64"
BLUE = "#28577C"
WARM = "#874312"
RED = "#922F39"
SKY = "#E9F2F9"
LIGHT = "#F2F6F9"
PINE = "#D9F3EC"
SAND = "#FFF0D7"
ROSE = "#FCE2E5"
PALETTE = {
    "E": (PINE, TEAL),
    "P": (SAND, WARM),
    "L": (ROSE, RED),
    "N": (LIGHT, GRAY),
    "U": ("#E9E7F8", "#554E82"),
    "X": ("#E1E7EC", "#4B5D69"),
}


def visual(kind, col, val, row):
    if (kind == "matrix" and col in (*range(3, 11), 12)) or (
        kind == "support" and col == 2
    ):
        return *PALETTE[val], True
    if kind == "owner" and col == 0:
        return {
            "сейчас": (PINE, TEAL, True),
            "при выборе": (SKY, BLUE, True),
            "удержание": (ROSE, RED, True),
        }[val]
    if kind == "cz" and col == 1 or kind == "windows" and col == 4:
        return (SAND, WARM, True) if val == 1 else (SKY, BLUE, True)
    if kind in ("plans", "slots", "times") and row[0] == "v2 • 6 × 6" and col < 2:
        return PINE, TEAL, True
    if (kind == "plans" and col == 7) or (kind == "times" and col == 5):
        return (ROSE, RED, True) if val < 0 else (PINE, TEAL, True)
    return None, None, col == 0


def book(data):
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(
        buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    )
    wb.set_properties(
        {
            "title": "DialogLab | S2 • Аудит корпуса v2",
            "author": "DialogLab",
            "created": datetime.datetime(2026, 12, 25),
        }
    )
    styles = {}

    def style(bg, fg=INK, bold=False, size=10, align="left", fmt=None, u=False):
        key = bg, fg, bold, size, align, fmt, u
        if key not in styles:
            options = {
                "bg_color": bg,
                "font_color": fg,
                "font_name": "Calibri",
                "font_size": size,
                "bold": bold,
                "align": align,
                "valign": "vcenter",
                "text_wrap": True,
                "underline": int(u),
            }
            if align == "left":
                options.update(indent=1)
            if fmt:
                options.update(num_format=fmt)
            styles[key] = wb.add_format(options)
        return styles[key]

    def setup(sh, color, folio):
        sh.hide_gridlines(2)
        sh.set_tab_color(color)
        sh.set_landscape()
        sh.set_paper(8)
        sh.fit_to_pages(1, 0)
        sh.set_margins(0.23, 0.23, 0.48, 0.48)
        sh.set_footer(
            f"&LDialogLab    /    S2    /    {folio:02d}&CТолько владельцу&R&P   /   &N"
        )
        sh.set_zoom(90)

    def merge(sh, row, a, b, msg, s):
        if a == b:
            sh.write_string(row, a, msg, s)
        else:
            sh.merge_range(row, a, row, b, msg, s)

    pages = sheet_data(data)
    intro = wb.add_worksheet("Старт")
    setup(intro, NAVY, 0)
    intro.fit_to_pages(1, 1)
    intro.center_horizontally()
    for i, w in enumerate((7, 21, 16, 16, 7, 21, 16, 16)):
        intro.set_column(i, i, w)
    merge(
        intro,
        0,
        0,
        7,
        "DIALOG LAB     /     ИССЛЕДОВАНИЕ     •     S2                                            25.12.2026    /    v2",
        style(NAVY, "#A9DED5", True, 10),
    )
    intro.set_row(0, 24)
    merge(
        intro,
        1,
        0,
        7,
        "Аудит корпуса     /     Рабочая книга владельца",
        style(NAVY, "#FFFFFF", True, 19),
    )
    intro.set_row(1, 41)
    merge(
        intro,
        2,
        0,
        7,
        "Не передавать экспертам. Здесь есть технические гипотезы и сведения о происхождении. Права не оформлены.",
        style(SAND, WARM, True, 11),
    )
    intro.set_row(2, 31)
    for a, z, title, small in [
        (0, 1, "20 + 16", "ход и отдельные аспекты"),
        (2, 3, "29", "карточек без аудио"),
        (4, 5, "18", "эпизодов в плане"),
        (6, 7, "29:45", "максимум по гипотезе"),
    ]:
        merge(
            intro,
            3,
            a,
            z,
            title,
            style(
                PINE if a % 4 == 0 else SKY,
                TEAL if a % 4 == 0 else BLUE,
                True,
                20,
                "center",
            ),
        )
        merge(
            intro,
            4,
            a,
            z,
            small,
            style(
                PINE if a % 4 == 0 else SKY,
                TEAL if a % 4 == 0 else BLUE,
                False,
                10,
                "center",
            ),
        )
    intro.set_row(3, 33)
    intro.set_row(4, 23)
    merge(
        intro,
        5,
        0,
        7,
        "Первое действие   /   Прослушайте T00 и T01 целиком на своей установке. Два WAV займут 3:24,14 при 1×. Сверьте лист «Владелец».",
        style("#FFFFFF", TEAL, True, 12),
    )
    intro.set_row(5, 39)
    merge(
        intro,
        6,
        0,
        7,
        "КАРТА КНИГИ     /     Откройте раздел по названию. Из него можно вернуться кнопкой «К началу».",
        style(TEAL, "#FFFFFF", True),
    )
    intro.set_row(6, 25)
    for i, (name, meta) in enumerate(pages.items()):
        r = 7 + i % 9
        col = 0 if i < 9 else 4
        bg = LIGHT if r % 2 else "#FFFFFF"
        intro.set_row(r, 32)
        intro.write_number(r, col, i + 1, style(bg, GRAY, True, 10, "center", "00"))
        intro.write_url(
            r,
            col + 1,
            f"internal:'{name}'!A1",
            style(bg, TEAL, True, 11, "left", u=True),
            name,
        )
        merge(intro, r, col + 2, col + 3, meta["title"], style(bg, INK))
    info = [
        "Как читать",
        "E означает доступную опору для разбора. P означает часть, L потерю при закрытии, U нехватку исходных сведений, N отсутствие выделенного повода, X отсутствие обмена о продаже.",
        "Позиция в финале учитывается отдельно. Коды наблюдаемости не являются баллами, исходами, NA или ND. Выдача и обучение закрыты.",
        "¹ В расчёте профилей и новых сочетаний не учитываются K3 и K7, входящие в правило отбора. Профиль показывает наличие E по другим шести K.",
        "² Повтор самого длинного WAV вместо надбавки в 20 %. Плюс 2 мин на бланк и 2 мин на вводную часть. «2 и 2» обозначает эти же две затраты.",
        "³ Открытые окна исключают маски и комментарий. Время дополнительно исключает ускорение. Строгий вариант также исключает сомнительные места. Это не время речи.",
        "⁴ Группы учитывают эпизоды, известные кампании, продавцов и выпуски. Явные и возможные связи покупателя даны отдельно. Общая публикация не доказывает тождество собеседников.",
        "ЦЗ упорядочен по срочности проверки неопределённости. 1 касается границ продаж и связей, 2 условий, 3 контекста. По всем карточкам вывод о пригодности отложен.",
        "Формы и слоты смоделированы. Бюджет включает калибровку только один раз. Обсуждение и арбитраж отдельно. Интервалы в секундах от начала "
        + VERSION
        + ".",
    ]
    for ix, text in enumerate(info, 16):
        intro.set_row(ix, 24 if ix == 16 else 34)
        merge(
            intro,
            ix,
            0,
            7,
            text,
            style(
                TEAL if ix == 16 else (LIGHT if ix % 2 == 0 else "#FFFFFF"),
                "#FFFFFF" if ix == 16 else INK,
                ix == 16,
                10,
            ),
        )
    intro.freeze_panes(3, 0)
    intro.write_number(25, 0, 19, style(PINE, TEAL, True, 10, "center"))
    intro.write_url(
        25,
        1,
        "internal:'Калькулятор'!A1",
        style(PINE, TEAL, True, 10, "left", u=True),
        "Калькулятор",
    )
    merge(
        intro,
        25,
        2,
        7,
        "Введите своё время после калибровки в копии книги. Не вводите оценки.",
        style(PINE, TEAL, True),
    )
    intro.set_row(25, 30)
    intro.print_area(0, 0, 25, 7)
    for idx, (title, meta) in enumerate(pages.items(), 1):
        sh = wb.add_worksheet(title)
        hue = TEAL if idx <= 5 else BLUE if idx <= 9 else WARM if idx <= 13 else GRAY
        setup(sh, hue, idx)
        widths = meta["widths"]
        for j, w in enumerate(widths):
            sh.set_column(j, j, w)
        last = len(widths) - 1
        limit = 1
        while sum(widths[: limit + 1]) < 120 and limit < last:
            limit += 1
        jump = 0
        while sum(widths[: jump + 1]) < 15 and jump < limit - 2:
            jump += 1
        for ri, height in enumerate((26, 33, 38, 49)):
            sh.set_row(ri, height)
        link = style(SKY, TEAL, True, 10, "center", u=True)
        merge(sh, 0, 0, jump, "", link)
        sh.write_url(0, 0, "internal:'Старт'!A1", link, "К началу")
        merge(
            sh,
            0,
            jump + 1,
            limit,
            f"DIALOG LAB     /     {idx:02d}     •     S2     /     ТОЛЬКО ВЛАДЕЛЬЦУ",
            style(NAVY, "#A9DED5", True, 10),
        )
        merge(
            sh,
            1,
            0,
            limit,
            meta["title"] + f"    /    {len(meta['rows'])}",
            style(NAVY, "#FFFFFF", True, 16),
        )
        merge(sh, 2, 0, limit, meta["subtitle"], style(SKY, BLUE, False, 10))
        for j, h in enumerate(meta["headers"]):
            sh.write_string(3, j, h, style(hue, "#FFFFFF", True, 10, "center"))
        for i, row in enumerate(meta["rows"], 4):
            lines = 1
            for col, val in enumerate(row):
                width = widths[col]
                compact = width <= 15
                bg, fg, bold = visual(meta["kind"], col, val, row)
                bg = bg or ("#FFFFFF" if i % 2 == 0 else LIGHT)
                fg = fg or (BLUE if col == 0 else INK)
                if isinstance(val, str):
                    if len(val) > 32500 or val.startswith(("=", "@", "+", "-")):
                        raise ValueError(f"Непредусмотренная строка {title} {i} {col}")
                    lines = max(
                        lines,
                        len(
                            textwrap.wrap(
                                val,
                                width=max(4, int(width * 0.92) - (1 if compact else 3)),
                            )
                        ),
                    )
                    sh.write_string(
                        i,
                        col,
                        val,
                        style(bg, fg, bold, 10, "center" if compact else "left"),
                    )
                else:
                    if type(val) not in (int, float):
                        raise TypeError((title, i, col))
                    pct = (meta["kind"], col) in (
                        ("cover", 10),
                        ("registry", 15),
                        ("times", 1),
                    )
                    fmt = "0.0%" if pct else "0.00#" if type(val) is float else "0"
                    sh.write_number(i, col, val, style(bg, fg, bold, 10, "center", fmt))
            sh.set_row(i, min(400, 10 + lines * 16))
        end = len(meta["rows"]) + 3
        sh.autofilter(3, 0, end, last)
        sh.freeze_panes(4, meta["freeze"])
        sh.repeat_rows(0, 3)
        sh.print_area(0, 0, end, last)
    calculator(wb, data["plans"], setup, style, merge)
    wb.close()
    return buf.getvalue()


def calculator(wb, plans, setup, style, merge):
    """Только планирование времени. Формулы не зависят от оценок."""
    ws = wb.add_worksheet("Калькулятор")
    setup(ws, TEAL, 19)
    ws.fit_to_pages(1, 1)
    ws.center_horizontally()
    for j, w in enumerate((16, 13, 16, 14, 15, 16, 14, 17)):
        ws.set_column(j, j, w)
    ws.write_url(
        "A1",
        "internal:'Старт'!A1",
        style(SKY, TEAL, True, 10, "center", u=True),
        "К началу",
    )
    merge(
        ws,
        0,
        1,
        7,
        "DIALOG LAB    /    ПРОВЕРКА ВРЕМЕНИ    •    БЕЗ ИМЁН И РЕШЕНИЙ",
        style(NAVY, "#FFFFFF", True),
    )
    merge(
        ws, 1, 0, 7, "Сколько займёт основная волна", style(NAVY, "#FFFFFF", True, 17)
    )
    merge(
        ws,
        2,
        0,
        7,
        "Меняйте только жёлтые ячейки в рабочей копии книги. До замера в них стоят предположения. Время калибровки уже входит.",
        style(SKY, BLUE),
    )
    ws.set_row(0, 24)
    ws.set_row(1, 35)
    ws.set_row(2, 34)
    for i, (label, initial, tip) in enumerate(
        (
            (
                "Инструктаж, с",
                120,
                "На человека за всю сессию. Включите чтение правил или учитывайте его отдельно.",
            ),
            (
                "На форму, с",
                120,
                "Заполнение вне плеера и другие активные затраты на одну запись.",
            ),
            (
                "Повторы, %",
                20,
                "Введите число 20 для надбавки в 20 %. Не дублируйте отметки во время прослушивания.",
            ),
            (
                "Лимит, мин",
                30,
                "Предел на одного человека. Не включает отдельную работу координатора и арбитраж.",
            ),
        ),
        4,
    ):
        merge(ws, i, 0, 1, label, style(LIGHT, INK, True, 11))
        ws.write_number(i, 2, initial, style(SAND, WARM, True, 13, "center", "0.00"))
        merge(ws, i, 3, 7, tip, style(LIGHT, GRAY))
        ws.set_row(i, 32)
    ws.data_validation(
        "C5:C7",
        {
            "validate": "decimal",
            "criteria": ">=",
            "value": 0,
            "ignore_blank": False,
            "error_message": "Введите неотрицательное число.",
        },
    )
    ws.data_validation(
        "C8",
        {
            "validate": "decimal",
            "criteria": ">",
            "value": 0,
            "ignore_blank": False,
            "error_message": "Лимит должен быть положительным.",
        },
    )
    for j, h in enumerate(
        (
            "Вариант",
            "Слот",
            "Аудио 1×, с",
            "Форм",
            "Вводная, с",
            "Повторы, с",
            "Итого, мин",
            "Запас, с",
        )
    ):
        ws.write_string(9, j, h, style(TEAL, "#FFFFFF", True, 10, "center"))
    ws.set_row(9, 29)
    for block, k in enumerate((6, 4)):
        p = plans[f"v2-6x{k}"]
        start = 10 + block * 7
        for i, s in enumerate(p["slots"], start):
            bg = LIGHT if i % 2 else "#FFFFFF"
            base = style(bg, INK, False, 11, "center")
            fmt = style(bg, INK, False, 11, "center", "0.00")
            ws.set_row(i, 23)
            ws.write_string(i, 0, "6 × " + str(k), style(bg, BLUE, True, 11, "center"))
            ws.write_string(i, 1, s["slot"], base)
            ws.write_number(i, 2, s["audio_ms"] / 1000, fmt)
            ws.write_number(i, 3, k, base)
            j = i + 1
            ws.write_formula(i, 4, "=$C$5", fmt, 120)
            ws.write_formula(i, 5, f"=C{j}*$C$7/100", fmt, s["audio_ms"] / 5000)
            ws.write_formula(
                i, 6, f"=(C{j}+E{j}+F{j}+D{j}*$C$6)/60", fmt, s["central_ms"] / 60000
            )
            ws.write_formula(
                i, 7, f"=($C$8-G{j})*60", fmt, (1800000 - s["central_ms"]) / 1000
            )
        row = start + 6
        merge(
            ws,
            row,
            0,
            5,
            "Максимум за человека и минимальный запас    /    6 × " + str(k),
            style(SKY, BLUE, True, 11),
        )
        fmt = style(SKY, BLUE, True, 11, "center", "0.00")
        ws.set_row(row, 27)
        ws.write_formula(
            row, 6, f"=MAX(G{start + 1}:G{row})", fmt, p["central_max_ms"] / 60000
        )
        ws.write_formula(
            row, 7, f"=MIN(H{start + 1}:H{row})", fmt, p["margin_ms"] / 1000
        )
    ws.conditional_format(
        "H11:H24",
        {
            "type": "cell",
            "criteria": "<",
            "value": 0,
            "format": wb.add_format({"bg_color": ROSE, "font_color": RED}),
        },
    )
    merge(
        ws,
        25,
        0,
        7,
        "Отрицательный запас означает превышение. До основной выдачи рассмотрите короткий план. После начала не меняйте пары и контакты.",
        style(SAND, WARM, True),
    )
    ws.set_row(25, 38)
    ws.print_area(0, 0, 25, 7)
