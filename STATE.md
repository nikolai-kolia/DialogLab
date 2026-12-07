# Текущее состояние DialogLab

## Точка продолжения

| Поле | Значение |
|---|---|
| Разрешённый объём | Исправления S2-prep и приёмка двух FLAC Shevelev завершены, пауза для независимого ревью |
| Основной корпус | `blocked_data`. 5 разработческих InfoBay, реестр 47 основных SH + 1 контекст. Из SH локально получены и технически приняты 2 основных. Число независимых продавцов/кампаний для теста не установлено |
| Родительский S2 | `in_progress / waiting_for_human`. Реальных первичных бланков 0. Доступ экспертов к новым аудио и проверка обезличивания ожидаются |
| Следующий этап | S3 — `not_started`. Нужна отдельная команда пользователя |
| Последний отчёт | [S2-prep после ревью](reports/stages/S2-prep_review.md), [акт по новому источнику](research/data/shevelev_intake.md), [исходный S2-prep](reports/stages/S2-prep.md) |
| Ветка и версия | main, база ревью 894a370. Коммит приёмки — `git log -1 --format=%H --diff-filter=A -- reports/stages/S2-prep_review.md` |
| Данные и методика | [Общий индекс](research/data/corpus_index.json), [таблица качества](research/data/shevelev_quality.csv), [рубрика 1.1](research/annotation/rubric.md), [манифест меток](research/annotation/label_manifest.json) |
| Среда | Codex Cloud, CPU, Python 3.12.14. Проверенная партия `data/raw/shevelev/4e12f5c376a6eb8fa32fbb6f`; локальные ASR и диагностика хранятся вне Git. ПК друга и ноутбук для расчётов не использовались |

## Что передано следующему чату

- [Методика](research/protocol.md), [словарь 30 вычисляемых и 4 отложенных признаков](research/features/feature_dictionary.csv) и [агрегаты на пяти звонках](research/features/pilot_summary.csv). Рабочая матрица `data/processed/S2-prep/pilot.json` проверена в чистом окружении. Для сверки выполнить `python research/features/summarize.py | diff - research/features/pilot_summary.csv` после полного прогона.
- [Инструкция независимому эксперту и координатору](research/annotation/instructions.md). При наличии собственных разрешённых WAV локальный бланк строится командой `python3 research/annotation/prepare_review.py --expert E01 --serve`. Технические проверки интерфейса не считаются экспертными оценками.

- [Реестр 33 проверенных источников](research/data/source_registry.csv), [итеративный журнал](research/data/search_log.md) и [ведомость файлов, лицензий и загрузки AxonData](research/data/S1_extended_access.md). В последней есть четыре прямые ссылки и порядок приёмки. Для обоих MP3 в двух изданиях совпадают ID и опубликованные SHA-256.
- В местном пилоте 10 WAV и 5 черновых ASR по 5 разговорам общей длительностью 47 мин 16 с. Для каждого файла и одного дополнительного демо совпали все 16 хешей. Восстановление WAV из корня проекта — `.venv/bin/python research/data/inspect_infobay.py`. [Данные по ID](research/data/dataset_audit.md) и [воспроизведение ASR](reports/stages/S1.md).
- Найдены 56 русскоязычных и 2 смешанных визита книжного магазина у академического хранителя, а также описание 1100 переписок об аренде автомобилей до запуска бота. Источники пока доступны как публикации. Подготовлены [шесть черновиков запросов](research/data/academic_requests.md), обращения не отправлялись.
- Приняты категории A/B/C/D и наблюдаемый следующий шаг как возможная отдельная цель. Сделка требует собственного свидетельства. [Решение D015](DECISIONS.md) · [Стратегия поиска](docs/DATA_SEARCH_STRATEGY.md). Из S0 действуют [задание исследования](docs/RESEARCH_BRIEF.md), [план ВКР](docs/THESIS_OUTLINE.md) и [карта первоисточников](REFERENCES.md).

## Блокер и ближайшее действие

Продолжение начинается с независимого ревью [акта](research/data/shevelev_intake.md), [отчёта](reports/stages/S2-prep_review.md) и решения D017. Два разговора пекарни подготовлены для внутреннего предпросмотра. Перед разметкой нужны разрешённый доступ экспертов, ручная проверка обеих сторон и финала, проверка персональных данных и итоговой копии. Следующий разрешаемый шаг по данным — закрытая передача оставшихся 46 файлов по тому же манифесту. Обучение и голосовое веб-приложение не запускались.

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
