# Текущее состояние DialogLab

## Точка продолжения

| Поле | Значение |
|---|---|
| Разрешённый объём | S2-audio-full, машинная разметка по звуку готова для проверки владельцем по всем 53 ID, включая отдельные C0 и IB. Ревью S2-expert-web остаётся отдельной задачей |
| Основной корпус | Все 48 SH технически приняты, 47 основных в 42 группах и один контекст. Для обучения сохраняется `blocked_data` из-за отсутствия независимых меток, проверенных ролей и независимого теста |
| Родительский S2 | `in_progress / waiting_for_human`. Реальных первичных бланков 0. Доступ третьих лиц и обезличивание ожидают подтверждения |
| Следующий этап | S3 — `not_started`. Нужна отдельная команда пользователя |
| Последний отчёт | [S2 · полная сверка](reports/stages/S2-audio-full.md), [пилот](reports/stages/S2-audio-astra.md), [S2-expert-web](reports/stages/S2-expert-web.md), [S2-QC](reports/stages/S2-QC.md), [S2-data](reports/stages/S2-data.md), [акт по первым двум FLAC](research/data/shevelev_intake.md), [предыдущее ревью](reports/stages/S2-prep_review.md) |
| Ветка и версия | main, база полной очереди e3bbec4. Ревизия реализации `git log -1 --format=%H --diff-filter=A -- reports/stages/S2-audio-full.md` |
| Данные и методика | [Квитанция сборки](research/data/shevelev_delivery_receipt.json), [качество по ID](research/data/shevelev_quality.csv), [диаризация по интервалам](research/data/shevelev_diarization.csv), [манифест меток](research/annotation/label_manifest.json) |
| Среда | Codex Cloud, CPU. Полная партия `data/raw/shevelev/733becf48a94cd75661a1073`, редакторские данные и машинные тексты под `data/interim/shevelev/733becf48a94cd75661a1073`. ПК друга и ноутбук в этот расчёт не входили |

## Что передано следующему чату

- Текущий комплект `private/S2-audio-full/delivery/`, версия `dl-full-1`, начало lock `425910d32454`. Для владельца предназначены DialogLab-01.zip … DialogLab-04.zip и отдельный DialogLab-Data.zip без медиа. Нет WAV IB, заполненных review.json и подтверждений. [Инструкция](research/intake/shevelev/full/README_RU.md) · [Методика § 3.1 и § 3.2](docs/S2_AUDIO_METHOD.md) · [Проверки, SHA-256 и сводка](reports/stages/S2-audio-full.md)
- Зафиксированы A, B и повторное прослушивание 671 окна, включая 957 сочетаний окна и дорожки. Для SH после машинного разбора остались 10 окон в 9 карточках. Контроль по всем источникам включает 41 окно. Плеер Chromium, выгрузка и восстановление правок, отказ при порче, сборка под Wine и отдельный импорт 48 SH в QC проверены на копиях. Исходная SQLite не изменена. Воспроизведение из закрытой области начинается с `python research/intake/shevelev/full/progress.py --refresh`, сверка выдачи `python research/intake/shevelev/full/check_release.py`. [Команды](research/intake/shevelev/full/REPRODUCE.md) · [D022](DECISIONS.md)

- Архивный пилот [Сверка на слух](research/intake/shevelev/astra/README_RU.md), версия `astra-blind-1`. Закрытый комплект `private/S2-audio-astra/delivery/DialogLab-Astra-Offline.zip` включает оба текста, звук шести записей и дополнение Windows QC. Независимый проход сохранён в `private/S2-audio-astra/blind/`. Прямой аудиовход сессии подтверждён, точная сборка модели не верифицирована. Сопоставление после фиксации прохода охватывает 260 фрагментов и 52 прежних окна. Сборка `python research/intake/shevelev/astra/build.py`, проверка `python research/tests/check_astra_pilot.py`. Прошли проигрывание, экспорт, восстановление и перезапуск, включая Windows-комплект под Wine. [Контрольные суммы](reports/stages/S2-audio-astra.md)

- Отдельный экспертный портал для двух и более независимых оценщиков. Реализованы адресный импорт разрешённых копий, персональные приглашения, независимые бланки, сравнение, согласование, арбитраж, расчёт согласия и экспорт. [Работа с порталом](research/annotation/portal/README.md) · [Compose и эксплуатация](research/annotation/portal/DEPLOY.md)

- [Методика](research/protocol.md), [словарь 30 вычисляемых и 4 отложенных признаков](research/features/feature_dictionary.csv) и [агрегаты на пяти звонках](research/features/pilot_summary.csv). Рабочая матрица `data/processed/S2-prep/pilot.json` проверена в чистом окружении. Для сверки выполнить `python research/features/summarize.py | diff - research/features/pilot_summary.csv` после полного прогона.
- [Инструкция независимому эксперту и координатору](research/annotation/instructions.md). При наличии собственных разрешённых WAV локальный бланк строится командой `python3 research/annotation/prepare_review.py --expert E01 --serve`. Технические проверки интерфейса не считаются экспертными оценками.

- [Реестр 33 проверенных источников](research/data/source_registry.csv), [итеративный журнал](research/data/search_log.md) и [ведомость файлов, лицензий и загрузки AxonData](research/data/S1_extended_access.md). В последней есть четыре прямые ссылки и порядок приёмки. Для обоих MP3 в двух изданиях совпадают ID и опубликованные SHA-256.
- В местном пилоте 10 WAV и 5 черновых ASR по 5 разговорам общей длительностью 47 мин 16 с. Для каждого файла и одного дополнительного демо совпали все 16 хешей. Восстановление WAV из корня проекта — `.venv/bin/python research/data/inspect_infobay.py`. [Данные по ID](research/data/dataset_audit.md) и [воспроизведение ASR](reports/stages/S1.md).
- Найдены 56 русскоязычных и 2 смешанных визита книжного магазина у академического хранителя, а также описание 1100 переписок об аренде автомобилей до запуска бота. Источники пока доступны как публикации. Подготовлены [шесть черновиков запросов](research/data/academic_requests.md), обращения не отправлялись.
- Приняты категории A/B/C/D и наблюдаемый следующий шаг как возможная отдельная цель. Сделка требует собственного свидетельства. [Решение D015](DECISIONS.md) · [Стратегия поиска](docs/DATA_SEARCH_STRATEGY.md). Из S0 действуют [задание исследования](docs/RESEARCH_BRIEF.md), [план ВКР](docs/THESIS_OUTLINE.md) и [карта первоисточников](REFERENCES.md).

## Блокер и ближайшее действие

Ближайшее действие владельца в S2 состоит в запуске Start.bat после извлечения только части 01 в папке с четырьмя ZIP. Если планируется слепой эталон, сначала выполнить его через reference.html до просмотра подсказок и сохранить reference.json. Основные правки в index.html выгружаются в review.json. Проверка очереди не присваивает human_reviewed. Старые правки пилота и локальную базу владельца не перезаписывать. Для продолжения после возврата файлов использовать запрос «Проверь мой review.json по lock полной версии dl-full-1, сохрани отдельную историю и перечисли остаточные вопросы без запуска S3».

Отдельно остаётся независимое ревью S2-expert-web на восьмисекундной технической фикстуре. Для первого реального назначения владелец выполняет ручную проверку w59VrNk4Ib0-07 и w59VrNk4Ib0-10 на своём Windows. Два ZIP для переноса хранятся в закрытой папке текущей сессии `private/S2-QC-delivery/`. Аудио восстанавливается из архива владельца. Технический пилот использовал отдельную базу. В принятой партии реальных ручных ревизий 0, все 48 записей ожидают проверки. Возврат изменённых записей — проверенный закрытый архив из `work/return`. [Инструкция](research/intake/shevelev/windows/START_RU.md) · [Контрольные суммы и проверки](reports/stages/S2-QC.md)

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
