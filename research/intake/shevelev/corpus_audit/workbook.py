"""Личная книга аудитора. Без аудио, макросов, формул, внешних ссылок и бланков."""

import io
from datetime import datetime
from textwrap import wrap

from . import core as c
from .build import tables

NAVY = "#172C42"
BLUE = "#245777"
GREEN = "#116757"
TEAL = "#107F77"
WARM = "#9C520E"
RED = "#A12E35"
INK = "#20344A"
BG = "#F2F6F9"
GREY = "#53677B"
PALETTE = {
    "E": ("#D9F0ED", GREEN),
    "P": ("#FFF1D1", WARM),
    "L": ("#FCE0E3", RED),
    "U": ("#E9EAF8", "#514A8A"),
    "N": ("#EBF1F6", GREY),
    "X": ("#E1E5EA", INK),
    "H": ("#FCE0E3", RED),
    "D": ("#EBF1F6", GREY),
    "R": ("#FFF1D1", WARM),
    "Разбор контакта": ("#D9F0ED", GREEN),
    "Отдельные аспекты": ("#FFF1D1", WARM),
    "Отложить": ("#FCE0E3", RED),
    "Стоп": ("#FCE0E3", RED),
    "Калибровка": ("#DDEBF7", BLUE),
    "Служебное": ("#E1E5EA", GREY),
    "Резерв": ("#EFE8FB", "#513F7F"),
    "Технабор": ("#E1E5EA", GREY),
}
TAGS = {
    "sell": "Автор продаёт",
    "probe": "Проверка",
    "reserve": "Резерв",
    "context": "Контекст",
    "tech": "InfoBay",
}


def span(limits):
    return "–".join(f"{n / 1000:.2f}".replace(".", ",") for n in limits)


def spans(values):
    return "\n".join(span(x) for x in values)


def state(r):
    if r.get("copy_alert"):
        return "Стоп"
    if r["layer"] == "reserve":
        return "Резерв"
    if r["layer"] in ("context", "tech") or r["level"] == "service":
        return "Вне отбора"
    if r["calibration"]:
        return "Калибровка"
    return "Без допуска"


def voice(r):
    if r.get("seller"):
        return r["seller"]
    if "channel" in r:
        return "Канал " + str(r["channel"])
    return c.TARGET.get(r.get("role_in_copy"), "Вне разбора")


def seconds(ms):
    return None if ms is None else ms / 1000


def ratio(a, b):
    if a is None or not b:
        return None
    return a / b


def workbook(data):
    import xlsxwriter

    buf = io.BytesIO()
    x = xlsxwriter.Workbook(
        buf,
        {
            "in_memory": True,
            "strings_to_numbers": False,
            "strings_to_urls": False,
            "strings_to_formulas": False,
        },
    )
    x.set_properties(
        {
            "title": "DialogLab • Аудит корпуса S2",
            "author": "DialogLab",
            "created": datetime(2026, 12, 25),
        }
    )

    def style(**values):
        return x.add_format(
            {
                "font_name": "Calibri",
                "font_size": 11,
                "font_color": INK,
                "valign": "vcenter",
                **values,
            }
        )

    title = style(bg_color=NAVY, font_color="white", font_size=15, bold=True, indent=1)
    desc = style(bg_color="#E0EFEF", font_color=GREEN, indent=1, text_wrap=True)
    head = style(
        bg_color=BLUE,
        font_color="white",
        bold=True,
        text_wrap=True,
        align="left",
        indent=1,
    )
    bl = style(font_size=11, bold=True, bg_color=TEAL, font_color="white", indent=1)
    sub = style(bg_color=BG, text_wrap=True, indent=1)
    link = style(
        bg_color="#E1EBF7", font_color=BLUE, underline=True, bold=True, indent=1
    )
    color = {
        key: style(
            bg_color=bg, font_color=fg, bold=True, align="center", text_wrap=True
        )
        for key, (bg, fg) in PALETTE.items()
    }
    cells = {}
    for parity, shade in enumerate(("white", BG)):
        props = {"bg_color": shade, "text_wrap": True, "indent": 1}
        cells[parity, None] = style(**props)
        cells[parity, "id"] = style(**props, font_color=BLUE, bold=True)
        for kind, fmt in (("frac", "0.0%"), ("s", "0.00"), ("n", "0")):
            cells[parity, kind] = style(bg_color=shade, num_format=fmt, align="center")
    s = data["summary"]
    all_rows = data["records"]
    rows = all_rows[:47]
    table = tables(data)
    landing = x.add_worksheet("Обзор")
    landing.hide_gridlines(2)
    landing.set_tab_color(NAVY)
    landing.set_zoom(90)
    landing.set_column(0, 0, 26)
    landing.set_column(1, 6, 16)
    landing.merge_range(
        "A1:G1", "DialogLab     /     Аудит корпуса     /     S2", title
    )
    landing.set_row(0, 37)
    landing.merge_range(
        "A2:G2",
        "25 декабря 2026     •     Закрытая рабочая книга владельца     •     Все выводы машинные. Допусков и экспертных бланков нет.",
        desc,
    )
    landing.set_row(1, 35)
    landing.merge_range("A4:G4", "01    Что сохранилось после обезличивания", bl)
    landing.set_row(3, 27)
    landing.write_row(
        4,
        0,
        ["Слой SH", "Файлы", "Эпизоды", "Контакт", "Аспекты", "Прочие", "Закрыто"],
        head,
    )
    landing.set_row(4, 29)
    for i, g in enumerate(("sell", "probe", "main", "reserve", "total"), 5):
        subpop = s["sh"][g]
        n = subpop["selection"]
        label = {**TAGS, "main": "Две группы вместе", "total": "Все копии SH"}[g]
        for j, val in enumerate(
            [
                label,
                subpop["contacts"],
                subpop["episodes"],
                n["contact"],
                n["part"],
                n.get("service", 0) + n.get("hold", 0),
                subpop["blocked_ms"] / subpop["duration_ms"],
            ]
        ):
            landing.write(
                i, j, val, cells[i % 2, "id" if not j else "frac" if j == 6 else "n"]
            )
        landing.set_row(i, 24)
    landing.merge_range(
        "A11:G11",
        "В двух основных группах столбец «Прочие» содержит служебные соединения. В резерве это случаи с неясной ролью. Доля закрытия взвешена по времени.",
        sub,
    )
    landing.set_row(10, 38)
    landing.merge_range(
        "A13:G13", "02    Куда перейти    /    фильтры работают по коду T", bl
    )
    landing.set_row(12, 27)
    tabs = []

    def sheet(
        name,
        heading,
        tip,
        headers,
        widths,
        values,
        types=None,
        freeze=1,
        accent=TEAL,
        overview=None,
    ):
        tabs.append((name, overview or heading))
        sh = x.add_worksheet(name)
        sh.hide_gridlines(2)
        sh.set_zoom(85)
        sh.set_tab_color(accent)
        sh.set_landscape()
        sh.fit_to_pages(1, int(len(values) < 20))
        sh.repeat_rows(0, 2)
        sh.set_footer("&LDialogLab    /    S2     •     Только владельцу&R&P   /   &N")
        c.require(len(headers) == len(widths), "Столбцы")
        for col, w in enumerate(widths):
            sh.set_column(col, col, w)
        stop = len(widths) - 1
        sh.merge_range(0, 0, 0, stop, heading, title)
        sh.set_row(0, 34)
        limit = next(
            (k for k in range(len(widths)) if sum(widths[: k + 1]) >= 110), stop
        )
        sh.merge_range(1, 0, 1, limit, tip, desc)
        sh.set_row(1, 44)
        sh.write_row(2, 0, headers, head)
        sh.set_row(2, 45)
        sh.freeze_panes(3, freeze)
        sh.autofilter(2, 0, len(values) + 2, len(headers) - 1)
        for idx, row in enumerate(values, 3):
            c.require(len(row) == len(headers), "Колонки " + name)
            lines = 1
            for col, (w, val) in enumerate(zip(widths, row, strict=True)):
                kind = (types or {}).get(
                    col, "id" if not col else "n" if isinstance(val, int) else None
                )
                if isinstance(val, str):
                    lines = max(
                        lines,
                        sum(
                            max(1, len(wrap(chunk, max(3, int(w * 0.81) - 3))))
                            for chunk in val.splitlines()
                        ),
                    )
                fmt = (
                    color[val]
                    if val in color and kind != "id"
                    else cells[idx % 2, kind]
                )
                if val is None:
                    sh.write_blank(idx, col, None, fmt)
                elif isinstance(val, str):
                    sh.write_string(idx, col, val, fmt)
                else:
                    sh.write_number(idx, col, val, fmt)
            # Узкий столбец с однобуквенным кодом не нуждается в переносе.
            sh.set_row(idx, min(400, max(27, 16 * lines + 10)))
        return sh

    priorities = [
        [
            "Владелец",
            "T00",
            "54,91–66,42",
            "Копия",
            "Можно ли узнать точку по сочетанию деталей об объекте обслуживания? Проверить также весь WAV и оба края в OwnerQC до любого допуска.",
        ],
        [
            "Владелец",
            "T01",
            "33,43–34,98",
            "Копия",
            "Различима ли привязка к месту под вторым голосом? Если нельзя исключить узнаваемость, сохранить запрет на выдачу.",
        ],
        [
            "Стоп",
            "T04",
            "16,40–18,55",
            "Копия",
            "Название подразделения при переводе. Отдельная защищённая редакция и новая проверка понадобятся только при выборе звонка.",
        ],
        [
            "Стоп",
            "T05",
            "109,70–115,10",
            "Копия",
            "Контрольное исключение длиннее прежнего. На копии остался совет автора. Голос под ним не восстанавливать.",
        ],
        [
            "При расширении",
            "T30",
            "148,07–154,06",
            "Источник",
            "Проверить смысл просьбы после обращения. Только для новой отдельной версии с контролем обоих краёв.",
        ],
        [
            "При расширении",
            "T41",
            "153,85–159,70",
            "Источник",
            "Уточнение будущего действия за именем. Не возвращать телефон, имя или косвенные указания места.",
        ],
        [
            "Оставить",
            "T33",
            "32,40–42,10",
            "Копия",
            "Различим перезвон после переключения. Для анализа условий предложения оснований нет.",
        ],
        [
            "Оставить",
            "T34 · T35",
            "Целиком",
            "Обе версии",
            "Служебные соединения того же эпизода. Повторный ручной разбор не нужен для решения о составе.",
        ],
        [
            "Оставить",
            "T40",
            "32,40–54,90",
            "Копия",
            "Доступен обмен о поставщике. Потеряна часть завершения в 97,03–106,42. Не переносить финал из T39.",
        ],
        [
            "Отложить",
            "T29 · T46",
            "Целиком",
            "Копия",
            "По T29 сторону можно уточнить только с исходником. У T46 даже исходная публикация не устанавливает продавца.",
        ],
        [
            "Исключить время",
            "T32 · T36 · T38",
            "Целиком",
            "Копия",
            "У T32 и T38 скорость ограничена источником. В T36 вероятно ускорение вставки, длительность не экстраполировать.",
        ],
        [
            "Ждать основания",
            "CZ",
            "Нет записей",
            "Внешний",
            "Сначала подтвердить права и происхождение. В реестре ещё нет ни одной полученной записи этого источника.",
        ],
    ]
    sheet(
        "Приоритеты",
        "Когда нужен человек",
        "Только первые две строки относятся к прежней калибровочной паре при решении о выдаче. Новых обязательных согласований для аудита нет.",
        ["Действие", "Код", "Фокус, с", "Версия", "Решение или основание"],
        [22, 20, 24, 17, 72],
        priorities,
        freeze=2,
        accent=WARM,
        overview="Два вопроса по калибровочной паре. Остальные строки справочные.",
    )
    sheet(
        "Реестр",
        "Что можно рассматривать    /    53 записи",
        "Выбор исследователя. «Контакт» допускает неполный финал. «Стоп» отмечает два специальных препятствия. Для всех записей выдача закрыта.",
        [
            "Код",
            "Группа",
            "Применимость",
            "Продавец",
            "Контроль",
            "Различимый обмен",
            "Что ограничивает вывод",
            "Обоснование",
            "Номер вызова",
            "Эпизод",
            "Длина, с",
            "Маски",
            "Закрыто",
        ],
        [11, 21, 24, 20, 20, 62, 60, 45, 34, 32, 14, 12, 14],
        [
            [
                r["code"],
                TAGS[r["layer"]],
                c.LEVELS[r["level"]],
                voice(r),
                state(r),
                r["heard"],
                r["loss"],
                ". ".join(r.get("reason", [])),
                r["id"],
                r["group"],
                seconds(r["duration_ms"]),
                r.get("mask_count"),
                ratio(r.get("muted_ms"), r["duration_ms"]),
            ]
            for r in all_rows
        ],
        {10: "s", 12: "frac"},
        2,
        overview="53 строки с причинами отбора, ограничениями и исходными ID.",
    )
    sheet(
        "Доступность",
        "Где есть материал для рассмотрения    /    47 × 9",
        "E  открытый обмен    •    P  часть    •    L  потеря    •    U  мало данных    •    N  повод не выделен    •    X  нет предмета продажи. Баллы, NA и ND оставлены экспертам.",
        ["Код", "Слой", "Продавец"]
        + list(c.FIELDS[:8])
        + ["Финал", "Начало", "Середина", "Конец", "Ситуация", "Применимость"],
        [10, 20, 19] + [8] * 8 + [12, 17, 17, 17, 27, 25],
        [
            [
                r["code"],
                TAGS[r["layer"]],
                voice(r),
                *r["obs"],
                *[c.SHAPE[z] for z in r["shape"]],
                c.FORM[r["form"]],
                c.LEVELS[r["level"]],
            ]
            for r in rows
        ],
        freeze=2,
        overview="Карта K1–K8 и различимости финальной позиции. Без оценок.",
    )
    sheet(
        "Опоры",
        "Интервалы в выданной копии",
        "Время в секундах. Несколько строк возможны для одного поля. При P интервал показывает лишь часть контекста. Пустое время не означает нулевой ответ.",
        [
            "Код",
            "Поле",
            "Содержание",
            "Видно",
            "Часть",
            "С, с",
            "До, с",
            "Две стороны",
            "Целые реплики обеих сторон",
        ],
        [10, 12, 27, 12, 12, 13, 13, 19, 24],
        [
            [
                p["code"],
                p["field"] if p["field"] != "finish" else "Финал",
                c.TITLES[c.FIELDS.index(p["field"])],
                p["visibility"],
                p["part"],
                seconds(p["start_ms"]),
                seconds(p["end_ms"]),
                *[
                    "Да" if b else "Часть" if b is False else None
                    for b in (p["both_voices"], p["both_whole"])
                ],
            ]
            for p in table["visibility"]
        ],
        {5: "s", 6: "s"},
        2,
        overview="Открытые интервалы для проверки на одной шкале, в секундах.",
    )
    sheet(
        "Потери",
        "Последствия 164 масок",
        "H  важный элемент    •    R  есть повтор или часть смысла    •    D  деталь    •    U  уже неясно. Один тип на маску. Секунды по разметке могут включать наложения.",
        [
            "Код",
            "Маска",
            "С, с",
            "До, с",
            "Тип",
            "Тема",
            "Что скрыто в источнике при подготовке копии",
            "Речь, с",
            "Продавец, с",
            "Слева",
            "Справа",
            "Причины склейки",
            "Части",
        ],
        [10, 12, 13, 13, 10, 26, 68, 14, 16, 19, 19, 37, 11],
        [
            [
                m["code"],
                m["mask"],
                seconds(m["start_ms"]),
                seconds(m["end_ms"]),
                m["effect"],
                c.TOPIC[m["topic"]],
                m["note"],
                seconds(m["speech_ms"]),
                seconds(m["seller_ms"]),
                c.EDGE_STATES[m["before"]],
                c.EDGE_STATES[m["after"]],
                ", ".join(m["reasons"]),
                ", ".join(map(str, m["parts"])),
            ]
            for m in table["masks"]
        ],
        {2: "s", 3: "s", 7: "s", 8: "s"},
        2,
        accent=WARM,
        overview="Все маски, их смысл, продолжительность по сторонам и края.",
    )
    sheet(
        "Роли",
        "Сторона предложения и сохранность речи",
        "A, B и C обозначают локальные голоса. Номер канала и первый голос не задают роль. «Целые» означает, что реплика полностью в одном открытом окне.",
        [
            "Код",
            "Сторона в копии",
            "Цель",
            "Ранее",
            "По источнику",
            "Первый целый голос",
            "Целые",
            "Всего",
            "Доля целых",
            "Открыто, с",
            "Все, с",
            "Доля времени",
            "Риск",
            "Действие при пересмотре",
        ],
        [10, 25, 11, 13, 17, 17, 13, 12, 15, 16, 15, 17, 53, 60],
        [
            [
                r["code"],
                c.TARGET[r["role_in_copy"]],
                r["seller"],
                ", ".join(r["previous_sellers"]),
                r["source_hypothesis"],
                r["first_whole_voice"],
                r["seller_whole"],
                r["seller_turns"],
                ratio(r["seller_whole"], r["seller_turns"]),
                seconds(r["seller_open_ms"]),
                seconds(r["seller_ms"]),
                ratio(r["seller_open_ms"], r["seller_ms"]),
                r["risk"],
                r["proposal"],
            ]
            for r in rows
        ],
        {8: "frac", 9: "s", 10: "s", 11: "frac"},
        overview="Целевой голос, расхождения и сохранность его реплик.",
    )
    sheet(
        "Пересмотр",
        "Локальные ориентиры    /    без изменения WAV",
        "Интервалы требуют проверки краёв при создании любой новой версии. «Источник» значит только закрытый контур владельца. Эта таблица не предназначена для автоматического применения.",
        ["Код", "Где", "Что сверять", "Маска", "С, с", "До, с", "Пояснение"],
        [11, 17, 26, 12, 12, 12, 70],
        [
            [
                h["code"],
                "Источник" if h["source"] == "source" else "Копия",
                c.RISKS.get(h["flag"], "Смысл маски"),
                h["mask"],
                seconds(h["start_ms"]),
                seconds(h["end_ms"]),
                h["note"],
            ]
            for h in table["checks"]
        ],
        {4: "s", 5: "s"},
        accent=WARM,
        overview="32 интервала для возможного пересмотра масок и отдельные риски.",
    )
    sheet(
        "Зависимости",
        "Группировать до отбора",
        "Компоненты обозначены первым по коду участником группы. Гипотеза об общем покупателе проверяет чувствительность. Она не устанавливает личность.",
        [
            "Код",
            "Внутри эпизода",
            "Выпуск",
            "Отрасль",
            "Направление для продавца",
            "Компонента",
            "Связь по описанию",
            "Общий покупатель",
            "Связь с парой",
            "Комментарий о ведущем",
        ],
        [10, 28, 21, 32, 23, 17, 18, 18, 16, 56],
        [
            [
                r["code"],
                " → ".join(r["episode_order"]),
                r["video"],
                r["industry"],
                r["direction"],
                r["component"],
                r["documented_component"],
                r["hypothetical_component"],
                "Да" if r["connected_to_calibration"] else "Не установлена",
                r["host_note"],
            ]
            for r in rows
        ],
        accent=BLUE,
        overview="Эпизоды в порядке публикации, выпуски и возможные связи сторон.",
    )
    sheet(
        "Время",
        "Секунды на шкале копии",
        "Верхняя граница не измеряет длительность разговора без помех. Строгий вариант дополнительно исключает edit, music, unclear и фоновую речь по карте. Окна перечислены в windows.csv.",
        [
            "Код",
            "Частей",
            "Всего",
            "Закрыто",
            "Доля",
            "Самая длинная маска",
            "Слабые края",
            "Маски H",
            "Без масок и совета",
            "Ранее",
            "Верхняя граница",
            "Строго",
            "Стоп по скорости",
        ],
        [10, 12, 13, 14, 14, 19, 15, 12, 19, 13, 16, 13, 17],
        [
            [
                r["code"],
                r["parts"],
                seconds(r["duration_ms"]),
                seconds(r["muted_ms"]),
                r["muted_ms"] / r["duration_ms"],
                seconds(r["longest_ms"]),
                r["weak_sides"],
                r["loss_masks"],
                *[
                    seconds(r[k])
                    for k in ("open_ms", "previous_ms", "timing_ms", "strict_ms")
                ],
                "Да" if r["timing_policy"]["speed"] else "Нет",
            ]
            for r in sorted(rows, key=lambda r: -r["muted_pct"])
        ],
        {2: "s", 3: "s", 4: "frac", 5: "s", 8: "s", 9: "s", 10: "s", 11: "s"},
        accent=BLUE,
        overview="Длительность, доля потерь и два ограничения для динамики.",
    )
    sheet(
        "Покрытие",
        "Сколько наблюдений имеют открытую опору E",
        "Первые две группы содержат 22 и 16 файлов. Эпизоды и компоненты считаются внутри объединения этих групп. Каждая строка имеет свой знаменатель.",
        [
            "Поле",
            "Содержание",
            "Автор, из 22",
            "Проверка, из 16",
            "Вместе, из 38",
            "Эпизоды, из 33",
            "Компоненты, из 7",
            "Резерв, из 9",
            "Все, из 47",
            "Из 20 контактов",
        ],
        [12, 25, 15, 15, 15, 16, 18, 14, 14, 16],
        [
            [
                k if k != "finish" else "Финал",
                c.TITLES[j],
                *[s["visibility"][g][k]["E"] for g in ("sell", "probe", "main")],
                s["by_unit"]["main"][k]["episodes"],
                s["by_unit"]["main"][k]["publications"],
                s["visibility"]["reserve"][k]["E"],
                s["visibility"]["total"][k]["E"],
                s["visibility_contact"]["main"][k]["E"],
            ]
            for j, k in enumerate(c.FIELDS)
        ],
        accent=BLUE,
        overview="Возможность анализа по каждой компетенции и группам.",
    )
    guide = [[key, value] for key, value in c.VIS.items()] + [
        [
            "E • граница",
            "В открытом интервале есть речь продавца и другой стороны. Это не вывод об успешности и не подтверждение применимости шкалы. В T15 часть реплики клиента на стыке с маской.",
        ],
        [
            "Финал",
            "Доступность последней различимой позиции. Для обращения через посредника это может быть только результат соединения. Факт оплаты неизвестен.",
        ],
        [
            "Контакт",
            "Различимы сторона, начало, ход и хотя бы часть завершения, есть обмен по существу. Критерий введён при аудите до экспертных ответов. Полнота исходного телефонного разговора неизвестна.",
        ],
        [
            "Аспекты",
            "Есть отдельные пригодные ситуации. Из них нельзя восстанавливать недостающие действия, финал или сделку.",
        ],
        [
            "Проверка",
            "Проверочные покупки. Цель наблюдения здесь у консультанта, который предлагает товар или услугу. Идентификаторы покупателей не верифицированы.",
        ],
        [
            "Резерв",
            "Разные по происхождению SH. Не пополнять ими основные группы по признаку доступности или по ответам.",
        ],
        [
            "T47",
            "Справочный отрывок до T29, вне 47. Содержит одну сторону и не является новым контактом.",
        ],
        [
            "InfoBay",
            "Проверка двух каналов по фрагментам, отдельно от SH. Номер указывает техническую дорожку, голоса на ней могут меняться.",
        ],
        [
            "Не передавать",
            "В книге есть ключи и описание потерь. Не давать книгу экспертам. Использовать у владельца, хранить закрыто. Копии, основания и права проверяются отдельно.",
        ],
        ["Версия", c.VERSION + "   /   " + s["derived"] + "   /   " + s["base"][:12]],
    ]
    sheet(
        "Справка",
        "Как читать аудит",
        "Пустая ячейка означает, что значение отсутствует или поле неприменимо. За эксперта не проставлены даже NA и ND.",
        ["Обозначение", "Толкование"],
        [25, 94],
        guide,
        accent=BLUE,
        overview="Легенда, ограничения и соответствие предыдущей версии.",
    )
    for i, (name, descr) in enumerate(tabs, 13):
        landing.write_url(i, 0, "internal:'" + name + "'!A1", link, name)
        landing.merge_range(i, 1, i, 6, descr, sub)
        landing.set_row(i, 25)
    j = 13 + len(tabs) + 1
    landing.merge_range(j, 0, j, 6, "03    Версия и доступ", bl)
    landing.set_row(j, 27)
    landing.merge_range(
        j + 1,
        0,
        j + 1,
        6,
        "owner-derived-1    /    "
        + s["base"][:12]
        + "    /    47 копий SH, T47 для контекста, 5 пар InfoBay. Не пересылать экспертам. Новых данных Центра нет.",
        sub,
    )
    landing.set_row(j + 1, 43)
    landing.print_area(0, 0, j + 1, 6)
    landing.fit_to_pages(1, 1)
    x.close()
    return buf.getvalue()
