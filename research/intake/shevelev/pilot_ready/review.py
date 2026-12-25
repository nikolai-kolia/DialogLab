"""Вторичный разбор карт v2. Нет повторного аудита исходников и массового изменения масок."""

from collections import Counter
from .clips import require
from .intervals import compare_findings, duration, inside, subtract
from .sources import VERSION, OLD_VERSION
from .case import DELTA, B

SHORT = "v2-6x4"
EXTENDED = "v2-6x6"
RESERVE = "without-T01"
FIELDS = tuple(f"K{i}" for i in range(1, 9)) + ("finish",)
LEVELS = ("высокий", "средний", "низкий")
SCALE = {
    "E": "открытая опора",
    "P": "частично",
    "L": "скрыто маской",
    "U": "мало исходных данных",
    "N": "нет ситуации",
    "X": "нет самостоятельного обмена",
}
TOPICS = {
    "start": "начало",
    "reaction": "реакция",
    "end": "завершение",
    "offer": "предложение",
    "route": "перевод и адресат",
    "objection": "возражение",
    "argument": "довод",
    "noise": "фон",
    "id": "идентификатор",
    "need": "потребность",
}
EFFECT = {
    "D": "деталь",
    "R": "частично восполнимо",
    "H": "потерян значимый элемент",
    "U": "неясно в публикации",
}
# Только указатели, которые нужны владельцу при UAT самой копии, без исходной речи или контекста оценщика.
FOCUS = {
    "T01": (
        41000,
        43950,
        "Слышно ли в обоих голосах что-то, позволяющее узнать человека или место?",
    ),
    "T06": (
        283000,
        291000,
        "Позволяет ли сочетание географических деталей и темы узнать организацию?",
    ),
    "T07": (
        83450,
        113410,
        "Понятен ли обмен между двумя разрывами, особенно с 103,17 до 105,22 с? Не домысливайте адресата.",
    ),
    "T09": (
        23000,
        40910,
        "Достаточно ли открытой части, чтобы различить предмет обмена после пропуска?",
    ),
    "T11": (
        105000,
        119700,
        "Слышны ли личные сведения в посторонней беседе? Можно ли отделить её от ответа?",
    ),
    "T12": (
        97500,
        111500,
        "Сохранилась ли связь довода с вопросом по обе стороны разрыва?",
    ),
    "T15": (
        800,
        20400,
        "Можно ли различить того, кто предлагает товар, по действиям, а не порядку голосов?",
    ),
    "T17": (
        166000,
        188000,
        "Можно ли узнать объект по совокупности открытых деталей? Учтите и более раннее упоминание места.",
    ),
    "T18": (
        79000,
        122000,
        "После смены голоса и монтажного стыка можно отделить условия двух вариантов?",
    ),
    "T19": (
        1650,
        18000,
        "Можно ли определить роль по предложению, несмотря на звуковое оформление?",
    ),
    "T20": (
        13000,
        22500,
        "После стыка на 18,38 с можно отличить консультанта от посредника?",
    ),
    "T23": (
        35900,
        45000,
        "Что осталось различимым по обе стороны разрыва? Не восполняйте скрытое препятствие догадкой.",
    ),
    "T25": (
        131890,
        139230,
        "Позволяют ли должность и описание объекта вместе узнать точку?",
    ),
    "T28": (0, 12000, "Понятно ли по открытой части, кто предлагает услугу?"),
    "T31": (
        109700,
        128900,
        "Можно ли узнать объект по устройству и режиму работы? Ответ посредника не переносите на другого участника.",
    ),
    "T42": (
        58700,
        68750,
        "Сохранился ли смысл довода без ссылки? Границу у ссылки не сдвигайте.",
    ),
    "T44": (
        0,
        12500,
        "В открытом начале нет остатка имени? Понятна ли функция продавца?",
    ),
}
# Повод вернуться к границам только в отдельном, будущем задании. Сопоставляется с v2.
FUTURE = {
    "T02": "Нужна ли вообще инструкция перевода при отсутствии разговора с адресатом? Разговор оставить частичным.",
    "T04": "До любой выдачи нужна новая маска с проверкой обоих краёв. После правки остался слышимый идентификатор?",
    "T05": "Удерживать. В другой версии исключить всю вставку и проверить края. Отделяется ли речь участников без подсказки автора?",
    "T08": "При рассмотрении резерва отделяется ли посторонняя подсказка без потери целевого обмена?",
    "T10": "Возможна ли нейтральная инструкция о времени без раскрытия имени? До проверки финал считать потерянным.",
    "T14": "Отказаться от возврата личных обстоятельств. При включении достаточно ли открытого обмена для ограниченной задачи?",
    "T21": "Отделяется ли нейтральное условие услуги от названий и цены? Рассматривать только оба края с контекстом.",
    "T24": "Распознаются ли сведения о постороннем человеке? При сомнении удерживать обе стороны разрыва.",
    "T26": "При возвращении к резерву узнаваемы ли участники по деталям оплаты и заказа в совокупности?",
    "T27": "Может ли нейтральная часть повода звучать отдельно от представления? Оставить начало закрытым до проверки.",
    "T29": "Различимы ли предмет и сторона предложения без реквизитов? Отрезанный конец этим не восстановить.",
    "T30": "Слышны ли предмет и реакция без обращения и сведений о месте? Границу проверять только после обращения.",
    "T32": "Удерживать личные детали. Даже при возврате нейтрального намерения исходный темп восстановить нельзя. Нужен ли ограниченный разбор?",
    "T33": "Краткая категория не возвращает обсуждение. Уместно ли ограничиться контактом через посредника без раскрытия?",
    "T36": "Может ли сочетание даты и условий опознать лицо? До решения сохранять в резерве без временных выводов.",
    "T37": "Слышно ли что-либо о третьем лице по краям? Фон не приписывать участникам.",
    "T39": "Отделяется ли категория от поставщика и звукового сигнала? Не подсказывать предмет другим контактом.",
    "T40": "Различимо ли намерение без имени и связи между объектами? Не открывать прощание ради числа секунд.",
    "T41": "Восстанавливается ли взаимное уточнение после обращения без контактных данных? Не снимать маску с препятствия.",
    "T43": "Достаточен ли открытый контекст? Не возвращать короткую реплику у названия.",
    "T45": "Можно ли отделить нейтральный переход от адреса? Не считать ориентир подтверждением.",
}


def selection(data):
    plans = data["plans"]
    short, large, backup = [plans[k] for k in (SHORT, EXTENDED, RESERVE)]
    require(
        set(short["ids"]) < set(large["ids"])
        and (set(short["ids"]) - {"T01"}) | {"T25"} == set(backup["ids"])
        and backup["calibration"] == ["T00", "T12"],
        "Другие составы",
    )
    require(set(FOCUS) == set(large["ids"]) - {"T00"}, "Неполная очередь")
    require(
        [
            row["code"]
            for row in data["owner"]
            if row["code"] not in FOCUS and row["code"] != "T00"
        ]
        == ["T04", "T05"],
        "Смена вопросов",
    )
    for code, (a, b, _) in FOCUS.items():
        require(0 <= a < b <= data["rows"][code]["duration_ms"], "Границы " + code)
    return short["ids"], large["ids"]


def classify(row, options, reuse_prior=False):
    """Тяжесть ограничения для интерпретации. Не вероятность утечки и не обязательный объём действий."""
    code = row["code"]
    risk = []
    if code == "T01":
        risk.append("проверить всю новую версию и слабый голос")
    if row["copy_alert"]:
        risk.append("удержание копии по v2")
    if not reuse_prior and any(
        f[0] in ("quasi", "location", "background") for f in row["flags"]
    ):
        risk.append("проверить открытые косвенные признаки или постороннюю речь")
    if code in ("T26", "T36", "T40", "T41"):
        risk.append("контекст может опознаваться в совокупности")
    lost = [field for field, value in zip(FIELDS, row["obs"]) if value == "L"]
    if lost:
        risk.append("потеря опоры под маской " + ", ".join(lost))
    if risk:
        return LEVELS[0], risk
    if row["obs"] != "XXXXXXXXX":
        if options:
            risk.append("уточнить запас у границы в отдельной версии")
        if any(m["effect"] == "H" for m in row["masks"]):
            risk.append("существенная часть обмена потеряна")
        if risk:
            return LEVELS[1], risk
    return LEVELS[2], [
        "сохранить ограничения без изменений копии"
        if row["masks"]
        else "нет масок, ограничения источника отдельно"
    ]


def plan_action(row, options, priority, short, large, reuse_prior):
    c = row["code"]
    flag_spans = [f[1:3] for f in row["flags"] if f[0] != "speed"]
    if c == "T01":
        return (
            "сейчас, вся Б",
            [DELTA],
            "Оставить A. Проверить Б целиком и оба голоса справа. При сомнении остановить выдачу.",
            FOCUS[c][2],
        )
    if reuse_prior:
        return (
            "повтор не запрашивать",
            [],
            "Оставить исходную версию. Формальный QC отдельно.",
            "",
        )
    if c in large:
        phase = "только при выборе 12 или 18" if c in short else "только при выборе 18"
        action = "Одна полная проверка с фокусом. При сомнении отложить."
        if c == "T12":
            phase += " или как резерв до начала"
        if c == "T25":
            phase += " или при пересчёте без T01"
        return phase, [list(FOCUS[c][:2])], action, FOCUS[c][2]
    if priority == LEVELS[2]:
        return "не требуется", [], "Оставить ограничения v2.", ""
    spans = flag_spans + [x["span"] for x in options]
    if not spans:
        spans = [m["span"] for m in row["masks"] if m["effect"] == "H"] or [
            [0, row["duration_ms"]]
        ]
    action = (
        "Удерживать до новой версии."
        if row["copy_alert"]
        else "Вне планов. Не расширять доступ."
    )
    return "только при пересмотре", spans, action, FUTURE[c]


def secondary(data, prior_copies):
    short, large = selection(data)
    cases = []
    all_masks = []
    for c, row in data["rows"].items():
        record = data["records"][c]
        policy = row["timing_policy"]
        history = compare_findings(record["findings"], record["masks"])
        masks = row["masks"]
        boundaries = record["masks"]
        opened = subtract(row["bounds"], boundaries + policy["comment"])
        timing = [] if policy["speed"] else opened
        strict = subtract(timing, policy["caution"])
        require(
            (policy["open_windows"], policy["timing"], policy["strict"])
            == (opened, timing, strict)
            and row["muted_ms"] == duration(boundaries)
            and row["mask_count"] == len(masks)
            and (row["timing_ms"], row["strict_ms"])
            == (duration(timing), duration(strict)),
            "Шкала " + c,
        )
        prior = [v for v in data["listening"]["proposals"] if v["code"] == c]
        inspect = [v for v in prior if v["status"] == "inspect_only"]
        for item in prior:
            require(
                item["masked"] == boundaries[item["mask"] - 1]
                and inside([item["span"]], boundaries) == [item["span"]],
                "Связь предложения",
            )
        reuse_prior = c in prior_copies
        require(
            not reuse_prior or prior_copies[c] == row["wav_sha256"],
            "Смена проверяемой версии",
        )
        priority, reasons = classify(row, inspect, reuse_prior)
        phase, spans, action, question = plan_action(
            row, inspect, priority, short, large, reuse_prior
        )
        categories = {
            "seller_relevant": [
                m["span"]
                for m in masks
                if m["seller_ms"]
                and (
                    m["effect"] == "H" or m["effect"] == "R" and m["seller_ms"] >= 2000
                )
            ],
            "seller_loss": [
                m["span"]
                for m in masks
                if m["effect"] == "H" and m["seller_ms"] and m["seller_ms"] > 0
            ],
            "seller_uncertain": [m["span"] for m in masks if m["seller_ms"] is None],
            "objection": [m["span"] for m in masks if m["topic"] == "objection"],
            "end": [
                m["span"]
                for m in masks
                if m["topic"] == "end" and m["effect"] in ("R", "H")
            ],
            "finish_or_closing": [
                m["span"]
                for m in masks
                if (m["topic"] == "end" and m["effect"] in ("R", "H"))
                or any(
                    m["span"] == x["masked"] and "K8" in x["potential"] for x in inspect
                )
            ],
            "partial_or_lost_finish": row["obs"][8] in ("L", "P"),
            "finish_lost_to_mask": row["obs"][8] == "L",
            "K8_lost_to_mask": row["obs"][7] == "L",
            "timing_interrupted": bool(masks),
            "speed_excluded": policy["speed"],
            "joins": row["parts"] - 1,
        }
        for n, m in enumerate(masks, 1):
            all_masks.append(
                dict(
                    code=c,
                    number=n,
                    priority=priority,
                    prior_options=[q for q in prior if q["mask"] == n],
                    actual_B=B if c == "T01" else None,
                    **m,
                )
            )
        cases.append(
            dict(
                code=c,
                priority=priority,
                priority_basis=reasons,
                owner_phase=phase,
                focus_ms=spans,
                proposal=action,
                question=question,
                profile=row["profile"],
                v2_obs=row["obs"],
                v2_loss=row["loss"],
                v2_risk=row["risk"],
                v2_options=prior,
                history=history,
                technical_flags=categories,
                time_windows=policy,
                masks=boundaries,
                duration_ms=row["duration_ms"],
                masked_ms=row["muted_ms"],
                masked_pct=row["muted_pct"],
                strict_ms=duration(strict),
                timing_ms=duration(timing),
                B_only_ms=duration([B]) if c == "T01" else None,
                version=row["version"],
                wav_sha256=row["wav_sha256"],
                record_sha256=row["record_sha256"],
                role_in_copy=row["role_in_copy"],
                v1_leads=[x for x in data["listening"]["from_v1"] if x["code"] == c],
            )
        )
    require(len(cases) == 47 and len(all_masks) == 164, "Масштаб анализа")
    cases.sort(key=lambda x: (LEVELS.index(x["priority"]), x["code"]))
    return dict(
        schema="pilot-mask-review/1",
        scope="owner-private",
        basis=OLD_VERSION,
        only_new=VERSION,
        fields=FIELDS,
        legend=SCALE,
        contacts=cases,
        masks=all_masks,
    )


def workload(data):
    """Сценарии и предельные бюджеты, без назначения. Тарифы времени не являются хронометражем."""
    out = {}
    for key in (EXTENDED, SHORT, RESERVE):
        plan = data["plans"][key]
        ids = plan["ids"]
        counts = Counter(c for s in plan["slots"] for c in s["ids"])
        pair = plan["calibration"]
        require(
            counts == Counter({c: 2 for c in ids})
            and len({data["rows"][c]["group"] for c in ids}) == len(ids)
            and len(plan["slots"]) == 6
            and sum(set(pair) <= set(s["ids"]) for s in plan["slots"]) == 2,
            "План пар",
        )
        lengths = {c: data["rows"][c]["duration_ms"] for c in ids}
        slots = []
        for slot in plan["slots"]:
            k = plan["block"]
            calls = slot["ids"]
            require(len(set(calls)) == len(calls) == k, "Состав слота")
            ms = sum(lengths[c] for c in calls)
            budget = 120000 + k * 120000 + round(1.2 * ms)
            stress = 120000 + k * 120000 + ms + max(lengths[c] for c in calls)
            require(
                (ms, budget, stress)
                == (
                    slot["audio_ms"],
                    slot["central_ms"],
                    slot["one_longest_replay_ms"],
                ),
                "Бюджет",
            )
            slots.append(
                {
                    "slot": slot["slot"],
                    "audio_ms": ms,
                    "central_ms": budget,
                    "one_repeat_ms": stress,
                }
            )
        total = sum(lengths.values())
        maximum = max(x["audio_ms"] for x in slots)
        n = len(ids)
        require(n * 2 == plan["forms"] and total == plan["all"]["audio_ms"], "Объём")
        out[key] = dict(
            mode="simulation_only",
            contacts=n,
            forms=n * 2,
            calibration=pair,
            calibration_ms=sum(lengths[c] for c in pair),
            outside_calibration=n - 2,
            slots=slots,
            unique_ms=total,
            max_slot_ms=maximum,
            central_max_ms=max(s["central_ms"] for s in slots),
            margin_ms=1800000 - max(s["central_ms"] for s in slots),
            stress_max_ms=max(s["one_repeat_ms"] for s in slots),
            max_form_at_20pct_ms=(1800000 - 120000 - maximum * 1.2) / plan["block"],
            max_replay_at_two_minutes_pct=round(
                100 * ((1800000 - 120000 * (k + 1)) / maximum - 1), 3
            ),
        )
    return out


def statistics(data, review, info, diff):
    cases = review["contacts"]
    flags = Counter(k for s in cases for k, v in s["technical_flags"].items() if v)
    total = sum(c["duration_ms"] for c in cases)
    muted = sum(c["masked_ms"] for c in cases)
    counts = {
        stage: dict(sum((Counter(s["history"][stage]) for s in cases), Counter()))
        for stage in ("used", "unique", "merged")
    }
    counts["raw"] = sum(s["history"]["raw_hits"] for s in cases)
    counts["ignored"] = sum(s["history"]["ignored_coarse"] for s in cases)
    counts["merged"]["overlap_pairs"] = sum(
        s["history"]["merged"]["overlap_pairs"] for s in cases
    )
    rows = [data["rows"][c] for c in data["rows"]]
    require(
        sum(s["duration_ms"] for s in review["masks"]) == muted
        and counts["merged"]["overlap_pairs"] == 0
        and counts["raw"] - counts["ignored"] == counts["used"]["count"],
        "Объединение",
    )
    base = dict(
        contacts=len(cases),
        masks=len(review["masks"]),
        duration_ms=total,
        masked_ms=muted,
        mask_pct=round(100 * muted / total, 6),
        timing_ms=sum(c["timing_ms"] for c in cases),
        strict_ms=sum(c["strict_ms"] for c in cases),
        mask_history=counts,
        priorities=Counter(s["priority"] for s in cases),
        flags=flags,
        frequency=Counter(m["effect"] for m in review["masks"]),
        prior_availability={
            k: Counter(r["obs"][i] for r in rows) for i, k in enumerate(FIELDS)
        },
        option_counts=Counter(q["status"] for q in data["listening"]["proposals"]),
    )
    t = data["rows"]["T01"]
    signal = next(v["B"] for v in info["measurements"] if v["span_ms"] == DELTA)
    overlay = dict(
        code="T01",
        version=VERSION,
        duration_ms=t["duration_ms"],
        masks=1,
        prior_alerts=info["raw_overlap"],
        signal=signal,
        old_pct=round(100 * info["effect"]["before_ms"] / t["duration_ms"], 6),
        candidate_pct=round(100 * info["effect"]["after_ms"] / t["duration_ms"], 6),
        effect={
            k: v
            for k, v in info["effect"].items()
            if k.endswith("_ms") and not isinstance(v, list)
        },
        samples={k: v for k, v in diff.items() if isinstance(v, int)},
    )
    return dict(
        schema="s2-pilot-technical/1",
        previous=base,
        separate_candidate=overlay,
        plans=workload(data),
        applied_to_previous=0,
        automatic_confirmations=0,
        real_assignments=0,
        real_responses=0,
    )
