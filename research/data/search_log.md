# Журнал поиска S1

Дата сессии проекта — 6 декабря 2026 года. Поиск через веб-индекс, если в строке не указан отдельный API. Для воспроизведения приведены точные запросы. Группы A–C — начальный проход, D–K — уточнения по названиям источников, зеркалам и смежным областям.

| Группа | Строка запроса |
|---|---|
| A | «звонки продаж» аудио расшифровка датасет site:huggingface.co/datasets |
| A | русскоязычный датасет реальные телефонные диалоги продажи менеджер клиент конверсия исход лид звонок аудио расшифровка |
| B | Russian sales calls dataset transcripts real telemarketing sales calls Russian language audio outcomes Kaggle Zenodo |
| B | записи реальных звонков менеджеров по продажам послушать аудио примеры холодных звонков разбор записи лицензия |
| C | корпус телефонных разговоров русский язык колл-центр реальные продажи датасет Открытые данные аудио Golos NatSpeech Russian customer calls |
| C | Russian customer service dialogue real ecommerce Avito conversations dataset Russian buyers sellers negotiation dialogues |
| D | Bewise.ai тестовое data scientist диалоги продажи менеджера test_data.csv источник реальные звонки лицензия |
| D | датасет диалоги менеджера клиента продажи датасет транскрибация успешные неуспешные звонки GitHub Kaggle русский bewise |
| E | русские диалоги покупатель продавец корпус переговоры рынок реальные расшифровки корпус русской речи разговор в магазине купить транскрипция лицензия ОРД |
| E | Russian negotiation bargaining sales buyer seller Russian natural conversation corpus marketplace dataset Avito text Russian open license corpus service encounters shop |
| F | dataset Russian sales phone conversations transcribed call center site:zenodo.org OR site:kaggle.com/datasets OR site:github.com real sales dialogue russian |
| F | русская речь открытый набор данных реплики колл центра продажи операторы транскрипции аудио OpenSTT asr_calls ru аудиозаписи коммерческие звонки открытая лицензия |
| G | архив аудио звонки реальные b2b записи продажи слушать 100 звонков аудио холодные звонки скачать разбор на сайте правообладателя |
| G | корпус телефонных переговоров продажи русскоязычный исследование классификация успешности звонков менеджеров данные доступны запись русские диалоги продажи научная статья |
| H | "bewise" "dlg_id" github "test_data.csv" |
| H | "role" "dlg_id" "mango" github тестовое звонки менеджеров транскрибации |
| I | real Russian sales conversations dataset Russian marketplace Yandex Market questions answers product OZON Avito chats purchase negotiation dataset Kaggle Russian sales managers transcripts call B2B Russian commercial conversations github Zenodo |
| I | Russian sales negotiation real Russian conversations retail shop "corpus" spoken corpus service encounters Russia dialogue recordings TalkBank магазин corpus open field recordings |
| J | site:kaggle.com/datasets Russian sales calls Russian call center dialogue Bewise Russian real estate calls dataset |
| J | site:zenodo.org russian speech dataset commerce dialog negotiation Russian spoken service encounter transactions retail interviews OR торговля |
| K | InfoBay-AI call_center_audio_dual_channel_ru license real samples roles Russia AxonData russian-speech-recognition-dataset transcript paired call retail license sample |
| K | русскоязычный открытый датасет диалоги продажи менеджер клиент B2B разметка купить датасет speechpro MTS OpenSTT call center ASR голосовые вызовы Yandex SpeechSense демо аудио Yandex Cloud |
| R | реальные звонки продажи разговоры менеджеров корпус русский открытая лицензия выгрузка MANGO Zadarma UIS CoMagic разбор звонков аудио автодилеры примеры реальные звонки |
| R | т-банк T-One open benchmark phone calls Russian public dataset T-one telephony commercial customer call Russian transcripts open license FLEURS OpenSTT RuTelecom dataset |
| S | Russian natural retail shop buyer seller dataset audio annotated corpus Russian sales service encounters audio real open licensed сибирская торговая речь корпус НКРЯ продавец покупатель радиоцензура |
| S | "Pharma Sale" "1756465406.16342" AxonData Kaggle Russian sample GitHub transcript Russian speech recognition dataset data samples AxonLabs sales finance Russian audio |
| W | Russian B2B sales calls wholesale marketplace conversations "SAMPLE" InfoBay Russian sales calls public recordings dataset non-commercial transcripts similar calls |
| W | оптовая торговая площадка звонки продавцам оптовых продаж корпус записи переговоров датасет аудио исследование разметка звонков продажи лицензия |
| X | "продаж" "диалогов" датасет текст телефонные звонки русскоязычные переговоры менеджера "датасет" разметка реальные вузы |
| X | Russian real sales call dataset russian audio transcripts outcome expert labels openly available InfoBay AI AxonData Russian sales speech competition records telemarketing github open dataset Russian language |
| AC | "B2B.TRADE" записи звонков разговоров датасет аудио оптовая площадка открытые данные менеджеры архив аудиозаписей |
| AC | "B2BTRADE" Russian calls dataset recordings оптовых продаж площадка открытый корпус открытая лицензия Russian call center sales supplier dataset negotiations recordings non commercial |

## Результаты проходов

| Группы запросов | Что проверено по первичным источникам | Результат |
|---|---|---|
| A, B, C | Карточки MaratDV, AxonData, Adept, каталог Sber, примеры публикации реальных звонков | Появились коммерческие наборы, демофрагменты и смежные корпуса. Размер полного набора в карточке не определяет доступный объём. |
| D, H | Тест Bewise и поиск конкретных имён файлов и колонок | Веб-запросы H не дали результата. GitHub API нашёл решения. В одном README воспроизведено требование не выкладывать данные в Git. Проверенная таблица результата содержит шесть строк с вычисленными признаками. |
| E, I | Устный НКРЯ, исследование сельского магазина, вопросы Wildberries, Liva, SaaS Russian | В полевых примерах встречается реальная торговая речь, но нет открытого связанного аудиокорпуса. В WB есть реальные товарные вопросы. Liva доступна для просмотра на английском. SaaS Russian содержит сценарные параметры. |
| F, J, K | Kaggle и Zenodo через индекс, GitHub разработчиков, деревья HF | Выявлены InfoBay, OpenSTT и UniData. Kaggle содержит размещения MaratDV и AxonData, а Zenodo указан издателем как зеркало OpenSTT. Зеркала не учитывались как новые наблюдения. |
| G, R | Первоисточник «Центр звонков и продаж», Т-Банк о T-one, журнал МГПУ | У центра есть витрина по отраслям, но открытые права на корпус не обнаружены. Публикация Т-Банка описывает выпуск ASR-модели. Статья МГПУ выводит концептуальную модель по литературе. Эти два материала не передают размеченные сделки. |
| S, W, X | Расширенный поиск по телефону, лицензиям, сектору и уникальному ID; российское и многоязычное размещения AxonData; InfoBay, DataHive, Barbelo | У AxonData повторяется тот же ID Pharma Sale. Обнаруженные дополнительные образцы относятся к разговорам знакомых или к английскому языку. Запросы снова возвращают тех же поставщиков. |
| AC | Поиск по торговой площадке, упоминаемой в ASR демо MaratDV | Найдены справочные материалы о бизнесе. Публичный лицензированный архив новых разговоров или меток в просмотренной выдаче не выявлен. Совпадение тематики с InfoBay не устанавливает тождество записей. |

## Точные проверки каталогов и файлов

- **Hugging Face.** Прямой запрос стандартным HTTPS-клиентом к `/api/datasets` с `search=«звонки продаж» аудио расшифровка датасет` и `limit=10` получил `Tunnel connection failed: 403 Forbidden`. Выдача веб-интерфейса по той же строке через поисковый инструмент не открылась. Карточки, деревья, условия и доступные строки просмотрены через поиск по домену и последующее открытие адресов издателей.
- **Zenodo.** Для `/api/records?q="sales calls" AND Russian&size=3` прямой HTTPS-клиент также получил 403 при установке туннеля. Публикации отбирались через веб-поиск J. Ссылка OpenSTT на запись 4899885 проверена по [репозиторию издателя](https://github.com/snakers4/open_stt). Отрицательный ответ сети не считается пустой выдачей Zenodo.
- **Kaggle.** По группам J и S найдены витрины источников. Страница набора AxonData вернула поисковому инструменту оболочку без читаемых строк, а API `/api/v1/datasets/list?search=russian-call-center` из VM дал 403. [Издатель и ссылка на Kaggle](https://axonlab.ai/dataset/call-center-speech-dataset/)
- **GitHub.** Поиск репозиториев и API Git Trees отработали. Запросы `bewise nlp`, `bewise test_data.csv in:readme`, `"тестовое" "bewise" in:readme language:"Jupyter Notebook"` привели к публичным решениям. Для `"russian-speech-recognition-dataset" axon`, `"Call center data samples" Russian`, `телефонные продажи dataset`, `продажи dlg_id in:readme`, `Axonlabs datasets call center` API не вернул репозиториев. `org:InfoBay-AI Russian` вернул один целевой репозиторий. Дополнительно выполнены `"call center" Russian sample telephony license in:readme`, `"Russian" sales call recordings in:description`, `"call center" "RU" in:name`. По последнему запросу вновь найдены InfoBay и MaratDV. Поиск GitHub по названию репозитория не равнозначен полнотекстовому поиску всех файлов.
- **Проверка содержимого.** Для InfoBay, MaratDV и UniData прочитано дерево конкретной ревизии. Для WB и SaaS просмотрены строки веб-просмотрщика, для полевого исследования — примеры в статье. В GitHub-образце InfoBay скачаны все десять разрешённых дорожек, посчитаны их хеши, проверены парность и формат, выполнена локальная ASR. У AxonData проверены две папки и ссылки «Download file» для DOCX, веб-инструмент не смог прочитать бинарные файлы. Запрос на добавление хостов Hugging Face в облачную политику остался без подтверждения, настройки не изменились. Дополнительное подтверждение доступа к этим двум файлам по-прежнему нужно.
- **Контроль повторов.** У MaratDV GitHub, HF и Kaggle описывают один источник. У AxonData одинаковые ID в языковом и многоязычном репозиториях. У InfoBay образец взят из GitHub по зафиксированной ревизии, HF требует принять условия доступа. Повторные запросы по именам образцов и отрасли не дали второго доступного полноценного корпуса с наблюдаемыми исходами.

Проверки, права и ссылки для 17 отобранных источников приведены в [реестре](source_registry.csv). В него включены кандидаты, определяющие решение о данных. Обзорные материалы, витрины программ и зеркала не увеличивают число источников. [Исследование МГПУ](https://mgpu-media.ru/issues/issue-43/proektirovanie-i-upravlenie-proektami-v-sfere-obrazovaniya/model-telefonnykh-prodazh-na-vkhodyashchikh-zvonkakh.html) · [Публикация Т-Банка о T-one](https://habr.com/ru/companies/tbank/articles/929850/)
