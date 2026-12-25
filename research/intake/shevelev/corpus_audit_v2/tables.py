"""Представление проверенных данных для владельца. В таблицах нет экспертных полей для заполнения."""

from ..corpus_audit.core import FIELDS, FORM, GROUPS, LEVELS, SHAPE, TITLES
from .registry import GROUP_LABELS

ORDER = ("E", "P", "L", "U", "N", "X")
QUEUE = {
    "priority": "приоритет",
    "standard": "обычная",
    "comparison": "другая роль",
    "reserve": "резерв",
}
SCREEN = {
    "business_hypothesis": "предложение B2B?",
    "linkage": "проверить связь",
    "verify_hiring": "найм? отделить",
    "separate_retail": "розница отдельно",
}
WHY = {
    "first": "Проверить сначала",
    "second": "Второй проход",
    "third": "Уточнить контекст",
}


def stamp(ms, precision=2):
    unit = 10**precision
    full = int(ms * unit / 1000 + 0.5)
    mins, secs = divmod(full, 60 * unit)
    return (
        f"{mins}:{secs / unit:0{3 + precision}.{precision}f}".replace(".", ",")
        if precision
        else f"{mins}:{secs:02}"
    )


def span(x):
    return "–".join(f"{v / 1000:.2f}".replace(".", ",") for v in x)


def many(values):
    return ", ".join(map(str, values)) or "·"


def scenario_name(key):
    if key == "no-later-short":
        return "Без повторных • 12"
    if key == "no-later-contacts":
        return "Без повторных • 17 + 1"
    if key.startswith("without-"):
        return "Без " + key[8:] + " • 6 × 4"
    return ("Архив • " if key.startswith("input-") else "v2 • ") + key.split("-")[
        1
    ].replace("x", " × ")


def sheet_data(data):
    main = data["registry"]
    check = data["listening"]
    schedule = data["plans"]
    ranking = data["second"]
    picks = data["extension"]["options"]
    tables = {}

    def add(name, title, subtitle, headers, widths, values, freeze=1, kind="data"):
        rows = list(values)
        names = headers.split("|")
        if not (
            len(names) == len(widths)
            and rows
            and all(len(r) == len(names) for r in rows)
        ):
            raise ValueError(
                f"Размеры {name} {len(names)} {len(widths)} {len(rows[0])}"
            )
        tables[name] = {
            "title": title,
            "subtitle": subtitle,
            "headers": names,
            "widths": widths,
            "rows": rows,
            "freeze": freeze,
            "kind": kind,
        }

    add(
        "Владелец",
        "Проверить локально один раз",
        "Сейчас только T00 и T01 целиком. Вопросы встроены в полное прослушивание. Указана шкала копии owner-derived-1.",
        "Этап|Код|Участок, с|Вопрос при прослушивании|Что зависит от ответа|Основание для проверки|Вся копия, с|Версия|SHA-256 WAV",
        [17, 9, 21, 49, 49, 67, 13, 22, 43],
        [
            [
                r["when"],
                r["code"],
                span(r["span"]),
                r["question"],
                r["impact"],
                r["basis"],
                r["full_copy_ms"] / 1000,
                r["version"],
                r["wav_sha256"],
            ]
            for r in data["owner"]
        ],
        2,
        "owner",
    )
    add(
        "Матрица",
        "Наблюдаемость 47 контактов SH",
        "E открыто  /  P частично  /  L потеря  /  U мало сведений  /  N повод не выделен  /  X нет обмена. Позиция отдельно.",
        "Код|Слой|Класс v1|K1|K2|K3|K4|K5|K6|K7|K8|E из 8|Позиция|Предмет|Реакция|План v2|Краткое основание|Версия",
        [9, 20, 20, *([6] * 8), 9, 12, 15, 15, 22, 67, 21],
        [
            [
                r["code"],
                GROUPS[r["layer"]],
                LEVELS[r["level"]],
                *r["obs"][:8],
                r["obs"][:8].count("E"),
                r["obs"][8],
                SHAPE[r["exchange"]["subject"]],
                SHAPE[r["exchange"]["response"]],
                r["plan"],
                r["exchange"]["reason"],
                r["version"],
            ]
            for r in main
        ],
        1,
        "matrix",
    )
    add(
        "Ход",
        "Приоритетные 20 и состав первой волны",
        "Разбор целого хода возможен не при каждом типе использования. T04 удерживается. У T39 потеряна категория товара. Прав на выдачу здесь нет.",
        "Код|План v2|Слой|Секунды|E из 8|Роль|Эпизод по порядку|Что различимо|Ограничение|Особый риск|Входила в пример 6 × 6",
        [9, 21, 22, 12, 9, 10, 26, 65, 58, 51, 17],
        [
            [
                r["code"],
                r["plan"],
                GROUPS[r["layer"]],
                r["duration_ms"] / 1000,
                r["obs"][:8].count("E"),
                r["seller"],
                " → ".join(r["episode_order"]),
                r["heard"],
                r["loss"],
                r["risk"] or "Сохраняется риск узнавания голоса.",
                "да" if r["code"] in schedule["input-6x6"]["ids"] else "нет",
            ]
            for r in main
            if r["layer"] != "reserve" and r["level"] == "contact"
        ],
        1,
    )
    add(
        "Аспекты",
        "Дополнительная ценность 16 частичных",
        "Порядок разбора и минимум по времени различаются. Сравнение с 20. В колонке «6 + 1» отмечен вариант из семи, включающий T40.",
        "№|Код|Минимум 6|6 + 1|Секунды|Причина очередности|Опоры E|Редкие K5, K6|Новый эпизод|Новая группа|Новая отрасль|Новые K в отрасли и слое¹|Эпизод по порядку|Частичные P|Позиция|Слой",
        [7, 9, 13, 10, 12, 63, 29, 12, 12, 12, 12, 18, 26, 21, 12, 22],
        [
            [
                r["rank"],
                r["code"],
                *["да" if r["code"] in picks[z]["ids"] else "·" for z in ("6", "7")],
                r["duration_ms"] / 1000,
                r["why"],
                many(r["fields"]),
                many(r["rare"]),
                *[
                    "да" if r[f] else "нет"
                    for f in ("fresh_episode", "fresh_component", "fresh_industry")
                ],
                many(r["new_vs20"]),
                " → ".join(r["episode"]),
                many(r["partial"]),
                r["finish"],
                GROUPS[r["layer"]],
            ]
            for r in ranking
        ],
        2,
    )
    add(
        "Покрытие",
        "Пересчёт по полям и группам",
        "На каждой строке знаменатель равен числу контактов группы. Позиция отдельная. Колонки групп относятся только к E.",
        "Группа|Поле|Содержание|n|E|P|L|U|N|X|Доля E|Эпизодов с E|Групп с E|Групп с E при общем покупателе",
        [26, 11, 22, 8, *([7] * 6), 12, 14, 12, 23],
        [
            [
                label,
                "Позиция" if key == "finish" else key,
                TITLES[i],
                r["n"],
                *[r[s] for s in ORDER],
                round(r["E"] / r["n"], 5),
                r["E_episodes"],
                r["E_components"],
                r["E_possible"],
            ]
            for name, label in GROUP_LABELS.items()
            for i, key in enumerate(FIELDS)
            for r in [data["observable"][name]["fields"][key]]
        ],
        2,
        "cover",
    )
    add(
        "Планы",
        "Проверка вариантов нагрузки",
        "Проверены все 6 примеров. 2 мин на форму, 2 мин вводно, +20 % звука. Время в минутах. Максимум за одного человека.",
        "Вариант|Людей|Форм на чел.|Контактов|Вне калибровки|Всего форм|Макс., мин|Запас, с|E из 8 × n|Позиция E|Отраслей|Профилей¹|1× все WAV, мин|1× на двоих, мин|Команда, чел.-мин|Вне калибр. E|Исключены из примера|Добавлены|Замена роли|Все коды",
        [25, 9, 11, 12, 15, 11, 13, 12, 13, 13, 12, 12, 16, 15, 17, 13, 26, 26, 16, 54],
        [
            [
                scenario_name(name),
                r["people"],
                r["block"],
                r["all"]["count"],
                r["other"]["count"],
                r["forms"],
                round(r["central_max_ms"] / 60000, 3),
                round(r["margin_ms"] / 1000, 3),
                r["all"]["E"],
                r["all"]["fields"]["finish"],
                r["all"]["diversity"]["sectors"],
                r["all"]["diversity"]["profiles"],
                round(r["all"]["audio_ms"] / 60000, 3),
                round(r["team_audio_ms"] / 60000, 3),
                round(r["central_total_ms"] / 60000, 3),
                r["other"]["E"],
                many(r.get("removed", [])),
                many(r.get("added", [])),
                r.get("substitute", "·"),
                many(r["ids"]),
            ]
            for name, r in schedule.items()
        ],
        1,
        "plans",
    )
    add(
        "Слоты",
        "Индивидуальная нагрузка",
        "Первые две колонки обозначают гипотезу. E1–E6 не обозначают реальных людей. Столбцы +1/+2/+3 без вводной и повторов. Время в минутах.",
        "План|Слот|Контакты|Форм|Продажи|Проверки|1×, мин|Доп. 1 мин|Доп. 2 мин|Доп. 3 мин|20%, 2 и 2|50%, 3 и 2|Повтор самого длинного²|Предел на бланк, с|Форм калибр.|Форм других|1×, с",
        [25, 9, 39, 9, 11, 11, *([12] * 6), 17, 15, 12, 11, 13],
        [
            [
                scenario_name(name),
                r["slot"],
                many(r["ids"]),
                r["forms"],
                r["sell"],
                r["probe"],
                *[
                    round(t / 60000, 3)
                    for t in (
                        r["audio_ms"],
                        *r["plus_minutes_no_brief_ms"],
                        r["central_ms"],
                        r["sensitivity"][-1]["total_ms"],
                        r["one_longest_replay_ms"],
                    )
                ],
                r["limit_per_form_ms"] / 1000,
                r["calibration_forms"],
                r["other_forms"],
                r["audio_ms"] / 1000,
            ]
            for name, p in schedule.items()
            for r in p["slots"]
        ],
        2,
        "slots",
    )
    add(
        "Сценарии",
        "Чувствительность времени",
        "Каждая строка включает 2 минуты на инструктаж человека. Запас дан до 30 минут. Координация и разрешение споров считаются отдельно.",
        "План|Повтор звука|Мин на форму|Макс., мин|Всего, чел.-мин|Запас, с|Кому сколько, мин",
        [25, 14, 14, 14, 16, 15, 76],
        [
            [
                scenario_name(name),
                s["replay_pct"] / 100,
                s["form_min"],
                round(s["max_ms"] / 60000, 3),
                round(s["team_ms"] / 60000, 3),
                round((1800000 - s["max_ms"]) / 1000, 3),
                "   ".join(
                    f"{r['slot']} {r['sensitivity'][i]['total_ms'] / 60000:.2f}".replace(
                        ".", ","
                    )
                    for r in p["slots"]
                ),
            ]
            for name, p in schedule.items()
            for i, s in enumerate(p["sensitivity"])
        ],
        1,
        "times",
    )
    add(
        "Пары",
        "Одинаковая версия для двух разных людей",
        "План, не назначение. Калибровка только в первой паре. Реальные личности, адресные основания и независимость ещё придётся проверить.",
        "Вариант|Слоты|Общие коды|Всего|Без калибровки|Калибровка|Копия|Рубрика",
        [25, 16, 27, 10, 18, 18, 21, 14],
        [
            [
                scenario_name(name),
                many(r["pair"]),
                many(r["ids"]),
                len(r["ids"]),
                r["other_count"],
                many(t for t in r["ids"] if t in p["calibration"]),
                p["qc"],
                p["rubric"],
            ]
            for name, p in schedule.items()
            for r in p["pairs"]
        ],
        2,
    )

    add(
        "ЦЗ",
        "29 кандидатов Центра звонков и продаж",
        "Снимок от 25.12.2026. По 403 на этапе CONNECT сервер издателя не проверен. Предположения только для координатора. Аудио и права не получены.",
        "Код|Очередь|Тип|Проект|№|Секунды|Тема|Возможная задача|Связь с прошлым|Сопоставимость|Что проверить|Другие в срезе|В проекте всего|Статус|Старая очередь|Страница из снимка|Звук и K|Текст",
        [10, 11, 14, 10, 7, 10, 32, 36, 43, 42, 58, 14, 13, 22, 17, 50, 16, 42],
        [
            [
                r["id"],
                r["order"],
                r["scope"],
                r["project"],
                r["number"],
                r["duration_s"],
                r["topic"],
                r["goal"],
                r["history"],
                r["analogue"],
                r["uncertainty"],
                many(r["same_project"]),
                r["catalog_project_count"],
                SCREEN[r["screen"]],
                r["old_queue"],
                r["url"],
                "не проверены",
                r["text"],
            ]
            for r in sorted(data["catalogue"], key=lambda x: (x["order"], x["id"]))
        ],
        2,
        "cz",
    )
    add(
        "Маски",
        "Предложения по информативности",
        "Только интервалы проверки по закрытому оригиналу, не границы возврата. Ни одна копия не изменена. Повтор K в контакте не суммировать.",
        "Код|№ маски|Маска в копии, с|Изученная часть, с|Приоритет|Поля под вопросом|Обоснование и ограничение|Решение на этом шаге|Версия",
        [9, 10, 23, 23, 12, 17, 62, 23, 21],
        [
            [
                w["code"],
                w["mask"],
                span(w["masked"]),
                span(w["span"]),
                w["priority"],
                many("позиция" if k == "finish" else k for k in w["potential"]),
                w["why"],
                "сохранить" if w["priority"] == 4 else "только рассмотреть",
                w["version"],
            ]
            for w in check["proposals"]
        ],
        1,
        "windows",
    )
    add(
        "Сигнал",
        "Адресная сверка отсчётов",
        "PCM16 mono 16 кГц. Для T00 и T01 проверены WAV из официальной поставки. Сравнение с 0.wav. Сквозная тишина не доказывает безопасность соседей.",
        "Код|Границы, с|В маске|Отсчётов|Ненулевых в копии|Ненулевых в источнике|Побайтно совпали|SHA-256 PCM копии|SHA-256 PCM оригинала",
        [10, 22, 13, 15, 17, 18, 16, 42, 42],
        [
            [
                t,
                span(r["span"]),
                "да" if r["inside"] else "нет",
                r["samples"],
                r["copy_nonzero"],
                r["source_nonzero"],
                "да" if r["identical"] else "нет",
                r["copy_pcm"],
                r["source_pcm"],
            ]
            for t, v in check["measurements"].items()
            for r in v
        ],
        1,
    )
    add(
        "Слух",
        "Что перепроверено моделью в v2",
        "Интервалы в секундах. Пересекающиеся воспроизведения нормализованы в итогах JSON. Полное прослушивание относится к v1.",
        "Код|Копия owner-derived-1, с|Оригинал в шкале 16 кГц, с|Что уточнено|Значение для отбора",
        [11, 33, 33, 68, 54],
        [
            [
                t,
                *[
                    many(
                        span(x["span"])
                        for x in check["receipts"]
                        if x["code"] == t and x["source"] == j
                    )
                    for j in ("copy", "source")
                ],
                v["observation"],
                v["action"],
            ]
            for t, v in check["notes"].items()
        ],
        1,
    )
    add(
        "Реестр",
        "Контакты SH и ограничения",
        "Один контакт на строку. Латинские буквы обозначают голоса внутри файла. Подтверждений и прав передачи по этой версии нет.",
        "Код|Слой|Класс v1|План v2|Профиль|Голоса|Продавец|Порядок|Форма|Направление|Отрасль|Длительность, с|Частей|Масок|Закрыто, с|Доля|Открыто³, с|Время³, с|Строго³, с|Содержание|Утрата|Риск|Причины|Текст|Акустика|Очередь до v1|Копия SHA-256",
        [
            10,
            21,
            21,
            19,
            25,
            11,
            12,
            26,
            21,
            19,
            26,
            15,
            10,
            10,
            13,
            11,
            13,
            13,
            13,
            65,
            58,
            54,
            51,
            35,
            34,
            17,
            44,
        ],
        [
            [
                r["code"],
                GROUPS[r["layer"]],
                LEVELS[r["level"]],
                r["plan"],
                r["profile"],
                r["annotated_voices"],
                r["seller"] or "не задан",
                " → ".join(r["episode_order"]),
                FORM[r["form"]],
                r["direction"],
                r["industry"],
                r["duration_ms"] / 1000,
                r["parts"],
                r["mask_count"],
                r["muted_ms"] / 1000,
                r["muted_pct"] / 100,
                *[r[k] / 1000 for k in ("open_ms", "timing_ms", "strict_ms")],
                r["heard"],
                r["loss"],
                r["risk"] or "Общий риск голоса",
                ". ".join(r["reason"]),
                r["text_use"],
                r["acoustic_use"],
                QUEUE[r["trace"]["queue"]],
                r["wav_sha256"],
            ]
            for r in main
        ],
        1,
        "registry",
    )
    add(
        "Опоры",
        "Отдельные опоры по каждому полю",
        "423 строки. Интервалы в пределах открытого участка одной части. Наличие опоры не заменяет заслушивание и основание эксперта.",
        "Код|Поле|Состояние|Основание|Часть и интервал, с|Редакция|Слышимый контекст|Ограничение",
        [10, 13, 12, 41, 38, 21, 61, 57],
        [
            [
                r["code"],
                s["field"] if s["field"] != "finish" else "позиция",
                s["state"],
                s["basis"],
                many(
                    "ч. " + str(x["part"]) + " • " + span(x["span"]) for x in s["spans"]
                ),
                r["version"],
                r["heard"],
                r["loss"],
            ]
            for r in main
            for s in r["support"]
        ],
        2,
        "support",
    )
    add(
        "Структура",
        "Чем различаются группы",
        "Группы и строки пересекаются. Складывать только непересекающиеся поднаборы. Неизвестный продавец не становится уникальным.",
        "Поднабор|Контактов|Эпизодов|Известных продавцов|Без ID продавца|Без ID клиента|Известных кампаний|Без кампании|Выпусков|Групп⁴|Групп с явными связями|Групп с общим покупателем|Сумма, с|Мин., с|Медиана, с|Макс., с|Масок|Закрыто, с|Частей|Со склейкой|Направление|Форма",
        [
            26,
            12,
            12,
            14,
            12,
            12,
            14,
            14,
            12,
            10,
            15,
            16,
            14,
            12,
            13,
            12,
            11,
            13,
            10,
            14,
            39,
            42,
        ],
        [
            [
                title,
                *[
                    r[f]
                    for f in (
                        "n",
                        "episodes",
                        "sellers",
                        "seller_unknown",
                        "client_unknown",
                        "campaigns",
                        "campaign_unknown",
                        "publications",
                        "components",
                        "explicit",
                        "possible",
                    )
                ],
                *[
                    r[f] / 1000
                    for f in ("duration_ms", "min_ms", "median_ms", "max_ms")
                ],
                r["masks"],
                r["muted_ms"] / 1000,
                r["parts_count"],
                r["multipart"],
                many(f"{k} {v}" for k, v in sorted(r["directions"].items())),
                many(f"{FORM[k]} {v}" for k, v in sorted(r["forms"].items())),
            ]
            for key, title in GROUP_LABELS.items()
            for r in [data["groups"][key]]
        ],
        1,
    )
    add(
        "Контроли",
        "Отдельный контекст и технические данные",
        "T47 относится к T29, не является новым контактом. По IB одно время на два синхронных канала. Оценивание не выполнялось.",
        "Код|Набор|Режим|Секунды|Частей|Основание|Ограничения",
        [10, 20, 23, 12, 10, 62, 55],
        [
            [
                r["code"],
                GROUPS[r["layer"]],
                r["profile"],
                r["duration_ms"] / 1000,
                r["parts"],
                r["heard"],
                r["loss"],
            ]
            for r in data["controls"]
        ],
        1,
    )
    add(
        "Признаки",
        "Существующие технические измерения",
        "Число записей с сохранённым значением. 0 здесь только счётчик наличия. Аудио ЦЗ отсутствует. Обучающих пар нет.",
        "Показатель|Семейство|Статус|SH из 47|Ход из 20|Часть из 16|Служ. из 2|Резерв из 9|IB из 5|Почему ограничено|Поле",
        [39, 19, 14, 10, 10, 12, 12, 11, 10, 55, 34],
        [
            [
                r["ru"],
                r["family"],
                "отложен" if r["status"] == "deferred" else "база 30",
                *[
                    r["counts"][k]["present"]
                    for k in ("all", "contact", "aspects", "service", "reserve", "ib")
                ],
                r["reason"],
                r["feature"],
            ]
            for r in data["features"]
        ],
        1,
    )
    return tables
