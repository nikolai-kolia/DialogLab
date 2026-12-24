# Текущее состояние DialogLab

## Точка продолжения

| Поле | Значение |
|---|---|
| Разрешённый объём | S2-owner-review выполнен в технических границах. Остановка для владельца. [План v2](docs/THESIS_OUTLINE.md) заменяет черновик S0. [Исследовательское задание](docs/RESEARCH_BRIEF.md) · [Критерии](ROADMAP.md) · [D023](DECISIONS.md) |
| Основной корпус | Все 48 SH технически приняты, 47 основных в 42 группах и один контекст. Для обучения сохраняется `blocked_data` из-за отсутствия независимых меток, проверенных ролей и независимого теста |
| Родительский S2 | `in_progress / waiting_for_human`. Реальных первичных бланков 0. Доступ третьих лиц и обезличивание ожидают подтверждения |
| Следующий этап | S3 — `not_started`. Нужна отдельная команда пользователя |
| Последний отчёт | [S2-owner-review](reports/stages/S2-owner-review.md) · [Зависимости эпизодов](reports/stages/S2-owner-groups.md) · [S2 · полная сверка](reports/stages/S2-audio-full.md), [пилот](reports/stages/S2-audio-astra.md), [S2-expert-web](reports/stages/S2-expert-web.md), [S2-QC](reports/stages/S2-QC.md), [S2-data](reports/stages/S2-data.md), [акт по первым двум FLAC](research/data/shevelev_intake.md), [предыдущее ревью](reports/stages/S2-prep_review.md) |
| Ветка и версия | main, база 69f20d9, данные owner-derived-1 от dl-full-1. Коммит подэтапа определяет `git log -1 --format=%H --diff-filter=A -- reports/stages/S2-owner-review.md` |
| Данные и методика | [Квитанция сборки](research/data/shevelev_delivery_receipt.json), [качество по ID](research/data/shevelev_quality.csv), [диаризация по интервалам](research/data/shevelev_diarization.csv), [манифест меток](research/annotation/label_manifest.json) |
| Среда | Codex Cloud, CPU. Полная партия `data/raw/shevelev/733becf48a94cd75661a1073`, редакторские данные и машинные тексты под `data/interim/shevelev/733becf48a94cd75661a1073`. ПК друга и ноутбук в этот расчёт не входили |

## Что передано следующему чату

- Основной результат в `private/S2-owner-review/`. Проверено 9 уточнений к 10 окнам в 8 записях. По шести карточкам изменены текст, тип слоя или маски, в трёх оставлена только интерпретация. Пять содержат неопределённость. Обе исходные пилотные расшифровки сохранены. Повторно прослушаны 34 контрольных окна. Проверены 48 исходных SH и 5 пар IB. Для 47 основных SH подготовлены закрытые кандидаты. В 42 копиях 164 маски на 981,06 с. На 5 копиях масок нет. Все записи требуют действий владельца. В архиве Git этих материалов нет.
- В закрытой папке `results/summary/` находятся changes.csv, registry.csv, coverage.json и records.json. Для воспроизведения запустить `python3 research/intake/shevelev/owner/build_owner.py --dry-run` из корня. Проверка готовой выдачи `python3 research/intake/shevelev/owner/check_owner.py`. Первая сборка хранится отдельно от актуальной. Изменённые возвраты отделять от программы повторной сборки и проверять по происхождению. [Инструкция Windows](research/intake/shevelev/owner/WINDOWS.md) · [Порядок первого назначения](research/annotation/portal/FIRST_ASSIGNMENT.md).
- Исходная выдача `private/S2-audio-full/delivery/`, версия `dl-full-1`, начало lock `425910d32454`. Для владельца предназначены DialogLab-01.zip … DialogLab-04.zip и отдельный DialogLab-Data.zip без медиа. Нет WAV IB, заполненных review.json и подтверждений. [Инструкция](research/intake/shevelev/full/README_RU.md) · [Методика § 3.1 и § 3.2](docs/S2_AUDIO_METHOD.md) · [Проверки, SHA-256 и сводка](reports/stages/S2-audio-full.md)
- Зафиксированы A, B и повторное прослушивание 671 окна, включая 957 сочетаний окна и дорожки. На момент выдачи SH в 9 карточках было 10 окон. Уточнения владельца теперь обработаны отдельной версией. Контроль по всем источникам включает 41 окно. Плеер Chromium, выгрузка и восстановление правок, отказ при порче, сборка под Wine и отдельный импорт 48 SH в QC проверены на копиях. Исходная SQLite не изменена. Воспроизведение из закрытой области начинается с `python research/intake/shevelev/full/progress.py --refresh`, сверка выдачи `python research/intake/shevelev/full/check_release.py`. [Команды](research/intake/shevelev/full/REPRODUCE.md) · [D022](DECISIONS.md)

- Архивный пилот [Сверка на слух](research/intake/shevelev/astra/README_RU.md), версия `astra-blind-1`. Закрытый комплект `private/S2-audio-astra/delivery/DialogLab-Astra-Offline.zip` включает оба текста, звук шести записей и дополнение Windows QC. Независимый проход сохранён в `private/S2-audio-astra/blind/`. Прямой аудиовход сессии подтверждён, точная сборка модели не верифицирована. Сопоставление после фиксации прохода охватывает 260 фрагментов и 52 прежних окна. Сборка `python research/intake/shevelev/astra/build.py`, проверка `python research/tests/check_astra_pilot.py`. Прошли проигрывание, экспорт, восстановление и перезапуск, включая Windows-комплект под Wine. [Контрольные суммы](reports/stages/S2-audio-astra.md)

- Отдельный экспертный портал для двух и более независимых оценщиков. Реализованы адресный импорт разрешённых копий, персональные приглашения, независимые бланки, сравнение, согласование, арбитраж, расчёт согласия и экспорт. [Работа с порталом](research/annotation/portal/README.md) · [Compose и эксплуатация](research/annotation/portal/DEPLOY.md)

- [Методика](research/protocol.md), [словарь 30 вычисляемых и 4 отложенных признаков](research/features/feature_dictionary.csv) и [агрегаты на пяти звонках](research/features/pilot_summary.csv). Рабочая матрица `data/processed/S2-prep/pilot.json` проверена в чистом окружении. Для сверки выполнить `python research/features/summarize.py | diff - research/features/pilot_summary.csv` после полного прогона.
- [Инструкция независимому эксперту и координатору](research/annotation/instructions.md). При наличии собственных разрешённых WAV локальный бланк строится командой `python3 research/annotation/prepare_review.py --expert E01 --serve`. Технические проверки интерфейса не считаются экспертными оценками.

- [Реестр 33 проверенных источников](research/data/source_registry.csv), [итеративный журнал](research/data/search_log.md) и [ведомость файлов, лицензий и загрузки AxonData](research/data/S1_extended_access.md). В последней есть четыре прямые ссылки и порядок приёмки. Для обоих MP3 в двух изданиях совпадают ID и опубликованные SHA-256.
- В местном пилоте 10 WAV и 5 черновых ASR по 5 разговорам общей длительностью 47 мин 16 с. Для каждого файла и одного дополнительного демо совпали все 16 хешей. Восстановление WAV из корня проекта — `.venv/bin/python research/data/inspect_infobay.py`. [Данные по ID](research/data/dataset_audit.md) и [воспроизведение ASR](reports/stages/S1.md).
- Найдены 56 русскоязычных и 2 смешанных визита книжного магазина у академического хранителя, а также описание 1100 переписок об аренде автомобилей до запуска бота. Источники пока доступны как публикации. Подготовлены [шесть черновиков запросов](research/data/academic_requests.md), обращения не отправлялись.
- Приняты категории A/B/C/D и наблюдаемый следующий шаг как возможная отдельная цель. Сделка требует собственного свидетельства. [Решение D015](DECISIONS.md) · [Стратегия поиска](docs/DATA_SEARCH_STRATEGY.md). Из S0 действуют [задание исследования](docs/RESEARCH_BRIEF.md), [план ВКР](docs/THESIS_OUTLINE.md) и [карта первоисточников](REFERENCES.md).

## Блокер и ближайшее действие

Открыть личный `private/S2-owner-review/delivery/Report.html`, начать с трёх приоритетных масок. Quick9 уже учтён. Для сравнения выбрать T00.flac, T01.flac и T07.flac из папки audio прошлой полной выдачи. Пять смысловых ограничений можно сохранить как неопределённость. Для правок установить `Owner-Review.zip` в отдельную чистую копию S2-QC с данными, первый раз запустить OwnerQC.bat, затем launcher.bat. Перед возвратом использовать backup.bat, return.bat, verify.bat. В прежней базе владельца 0 ревизий. Установка производных черновиков создаёт 47 стартовых ревизий без подтверждений. Нельзя считать их ручными правками.

Для проверки полных копий владелец извлекает малый ZIP и Owner-01.zip в отдельную личную папку, остальные три ZIP оставляет рядом и запускает Assemble.bat. Эта папка отделена от Windows QC. Независимое ревью портала пока не подтверждено. [Технический отчёт](reports/stages/S2-owner-review.md) описывает ограничения среды и проверки. Вопрос повтора слепой выборки решать с учётом `results/inputs/exposure.csv`. Четыре окна пересеклись с контекстом Quick9. Просмотренные данные не использовать как защищённый тест. Запрос продолжения «Продолжи S2 после owner-review. Сверь возврат Windows QC с owner-derived-1, сохрани историю и проверь остаточные маски. Без назначений и S3».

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
