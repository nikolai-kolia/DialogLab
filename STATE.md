# Текущее состояние DialogLab

## Точка продолжения

| Поле | Значение |
|---|---|
| Разрешённый объём | Подготовка S2-prep на пяти InfoBay выполнена. Пауза для независимого ревью |
| Статус основного корпуса S1 | `blocked_data`. Одна кампания, независимость участников и разнообразие исходов не установлены. [Расширенный аудит S1](reports/stages/S1_extended.md) |
| Родительский S2 | `in_progress`, первичная разметка `waiting_for_human`. Получено 0 экспертных бланков. Основной тест и выводы о надёжности ещё не готовы |
| Следующий этап | S3, `not_started`. Нужна отдельная команда пользователя |
| Последний отчёт | [S2-prep, проверки и критерии приёмки](reports/stages/S2-prep.md). Предыдущие результаты — [S1](reports/stages/S1.md) и [S0](reports/stages/S0.md) |
| Ветка и версия | `main`, исходный аудит `990c68e`. Коммит подготовки — `git log -1 --format=%H --diff-filter=A -- reports/stages/S2-prep.md` |
| Версии данных и методики | [S1-audit-v1](research/data/data_manifest.json), [рубрика 1.0](research/annotation/rubric.md), [манифест меток](research/annotation/label_manifest.json), экстрактор `S2-prep-v1` |
| Среда | Codex Cloud, CPU, Python 3.12.14. Дорожки, локальная ASR, русские векторы и полная матрица доступны в рабочей среде. [Воспроизведение](research/features/README.md) |

## Что передано следующему чату

- [Методика](research/protocol.md), [словарь 30 вычисляемых и 4 отложенных признаков](research/features/feature_dictionary.csv) и [агрегаты на пяти звонках](research/features/pilot_summary.csv). Рабочая матрица `data/processed/S2-prep/pilot.json` проверена в чистом окружении. Для сверки выполнить `python research/features/summarize.py | diff - research/features/pilot_summary.csv` после полного прогона.
- [Инструкция независимому эксперту и координатору](research/annotation/instructions.md). При наличии собственных разрешённых WAV локальный бланк строится командой `python3 research/annotation/prepare_review.py --expert E01 --serve`. Технические проверки интерфейса не считаются экспертными оценками.

- [Реестр 33 проверенных источников](research/data/source_registry.csv), [итеративный журнал](research/data/search_log.md) и [ведомость файлов, лицензий и загрузки AxonData](research/data/S1_extended_access.md). В последней есть четыре прямые ссылки и порядок приёмки. Для обоих MP3 в двух изданиях совпадают ID и опубликованные SHA-256.
- В местном пилоте 10 WAV и 5 черновых ASR по 5 разговорам общей длительностью 47 мин 16 с. Для каждого файла и одного дополнительного демо совпали все 16 хешей. Восстановление WAV из корня проекта — `.venv/bin/python research/data/inspect_infobay.py`. [Данные по ID](research/data/dataset_audit.md) и [воспроизведение ASR](reports/stages/S1.md).
- Найдены 56 русскоязычных и 2 смешанных визита книжного магазина у академического хранителя, а также описание 1100 переписок об аренде автомобилей до запуска бота. Источники пока доступны как публикации. Подготовлены [шесть черновиков запросов](research/data/academic_requests.md), обращения не отправлялись.
- Приняты категории A/B/C/D и наблюдаемый следующий шаг как возможная отдельная цель. Сделка требует собственного свидетельства. [Решение D015](DECISIONS.md) · [Стратегия поиска](docs/DATA_SEARCH_STRATEGY.md). Из S0 действуют [задание исследования](docs/RESEARCH_BRIEF.md), [план ВКР](docs/THESIS_OUTLINE.md) и [карта первоисточников](REFERENCES.md).

## Блокер и ближайшее действие

Остановиться на независимом ревью [отчёта S2-prep](reports/stages/S2-prep.md) и [решения D016](DECISIONS.md). На пяти разработческих звонках выполнены только измерения и проверка инструмента. Эксперты ещё не предоставили оценки, групп для полноценного обучения и защищённого теста недостаточно. Материалы отдельной сессии по видео здесь не искались и в выборку не включены.

Короткий запрос после получения ревью — «Прочитай STATE.md и отчёт S2-prep, учти замечания к методике и форме. Сохрани блокер корпуса и дождись отдельной команды на S3».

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
