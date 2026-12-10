# Текущее состояние DialogLab

## Точка продолжения

| Поле | Значение |
|---|---|
| Разрешённый объём | S2-expert-web реализован и проверен на технической фикстуре. Остановка для независимого ревью портала. Предыдущий подэтап — S2-QC |
| Основной корпус | Все 48 SH технически приняты, 47 основных в 42 группах и один контекст. Для обучения сохраняется `blocked_data` из-за отсутствия независимых меток, проверенных ролей и независимого теста |
| Родительский S2 | `in_progress / waiting_for_human`. Реальных первичных бланков 0. Доступ третьих лиц и обезличивание ожидают подтверждения |
| Следующий этап | S3 — `not_started`. Нужна отдельная команда пользователя |
| Последний отчёт | [S2-expert-web](reports/stages/S2-expert-web.md), [S2-QC](reports/stages/S2-QC.md), [S2-data](reports/stages/S2-data.md), [акт по первым двум FLAC](research/data/shevelev_intake.md), [предыдущее ревью](reports/stages/S2-prep_review.md) |
| Ветка и версия | main, база S2-expert-web e574035. Коммит подэтапа — `git log -1 --format=%H --diff-filter=A -- reports/stages/S2-expert-web.md` |
| Данные и методика | [Квитанция сборки](research/data/shevelev_delivery_receipt.json), [качество по ID](research/data/shevelev_quality.csv), [диаризация по интервалам](research/data/shevelev_diarization.csv), [манифест меток](research/annotation/label_manifest.json) |
| Среда | Codex Cloud, CPU. Полная партия `data/raw/shevelev/733becf48a94cd75661a1073`, редакторские данные и машинные тексты под `data/interim/shevelev/733becf48a94cd75661a1073`. ПК друга и ноутбук в этот расчёт не входили |

## Что передано следующему чату

- Отдельный экспертный портал для двух и более независимых оценщиков. Реализованы адресный импорт разрешённых копий, персональные приглашения, независимые бланки, сравнение, согласование, арбитраж, расчёт согласия и экспорт. [Работа с порталом](research/annotation/portal/README.md) · [Compose и эксплуатация](research/annotation/portal/DEPLOY.md)

- [Методика](research/protocol.md), [словарь 30 вычисляемых и 4 отложенных признаков](research/features/feature_dictionary.csv) и [агрегаты на пяти звонках](research/features/pilot_summary.csv). Рабочая матрица `data/processed/S2-prep/pilot.json` проверена в чистом окружении. Для сверки выполнить `python research/features/summarize.py | diff - research/features/pilot_summary.csv` после полного прогона.
- [Инструкция независимому эксперту и координатору](research/annotation/instructions.md). При наличии собственных разрешённых WAV локальный бланк строится командой `python3 research/annotation/prepare_review.py --expert E01 --serve`. Технические проверки интерфейса не считаются экспертными оценками.

- [Реестр 33 проверенных источников](research/data/source_registry.csv), [итеративный журнал](research/data/search_log.md) и [ведомость файлов, лицензий и загрузки AxonData](research/data/S1_extended_access.md). В последней есть четыре прямые ссылки и порядок приёмки. Для обоих MP3 в двух изданиях совпадают ID и опубликованные SHA-256.
- В местном пилоте 10 WAV и 5 черновых ASR по 5 разговорам общей длительностью 47 мин 16 с. Для каждого файла и одного дополнительного демо совпали все 16 хешей. Восстановление WAV из корня проекта — `.venv/bin/python research/data/inspect_infobay.py`. [Данные по ID](research/data/dataset_audit.md) и [воспроизведение ASR](reports/stages/S1.md).
- Найдены 56 русскоязычных и 2 смешанных визита книжного магазина у академического хранителя, а также описание 1100 переписок об аренде автомобилей до запуска бота. Источники пока доступны как публикации. Подготовлены [шесть черновиков запросов](research/data/academic_requests.md), обращения не отправлялись.
- Приняты категории A/B/C/D и наблюдаемый следующий шаг как возможная отдельная цель. Сделка требует собственного свидетельства. [Решение D015](DECISIONS.md) · [Стратегия поиска](docs/DATA_SEARCH_STRATEGY.md). Из S0 действуют [задание исследования](docs/RESEARCH_BRIEF.md), [план ВКР](docs/THESIS_OUTLINE.md) и [карта первоисточников](REFERENCES.md).

## Блокер и ближайшее действие

Следующий шаг — независимое ревью S2-expert-web на восьмисекундной технической фикстуре. Для первого реального назначения владелец выполняет ручную проверку w59VrNk4Ib0-07 и w59VrNk4Ib0-10 на своём Windows. Два ZIP для переноса хранятся в закрытой папке текущей сессии `private/S2-QC-delivery/`. Аудио восстанавливается из архива владельца. Технический пилот использовал отдельную базу. В принятой партии реальных ручных ревизий 0, все 48 записей ожидают проверки. Возврат изменённых записей — проверенный закрытый архив из `work/return`. [Инструкция](research/intake/shevelev/windows/START_RU.md) · [Контрольные суммы и проверки](reports/stages/S2-QC.md)

Для выдачи через портал, помимо подтверждения технической версии, проверенной копии и прав для конкретных получателей, требуется отдельное основание размещения на выбранной установке со сроком допуска. Реальных выпусков для портала и поступивших экспертных бланков по-прежнему 0. [Мост из Windows QC](research/annotation/portal/TRANSFER.md) Пригодность записей, независимость участников и качество диаризации относительно человеческого эталона остаются открытыми. Сохраняется `blocked_data` для обучения.

## Маршрутизация чтения

| Работа | Что читать сверх AGENTS.md и этого файла |
|---|---|
| Первый запуск | PROJECT_MEMORY.md целиком; REFERENCES.md; ROADMAP.md, S0; docs/COMPUTE_AND_STORAGE.md |
| Данные и разметка | PROJECT_MEMORY.md, разделы 1, 4–5; docs/RESEARCH_SPEC.md; текущий этап ROADMAP.md; research/protocol.md; research/annotation/instructions.md |
| Эксперименты | docs/RESEARCH_SPEC.md; протокол и разбиения после их создания; последние решения DECISIONS.md |
| Сценарии и продукт | PROJECT_MEMORY.md, разделы 6–9; docs/COMPUTE_AND_STORAGE.md; текущий подэтап S5 |
| Подготовка ВКР | PROJECT_MEMORY.md, разделы 3, 10–11; REFERENCES.md; фактические отчёты S4 и S6 |
| Передача другой машине | docs/COMPUTE_AND_STORAGE.md; templates/COMPUTE_REQUEST.md; конкретная конфигурация запуска |
| Новый диалог о статье | research/RESEARCH_HANDOFF.md после S4 и только указанные в нём артефакты |
