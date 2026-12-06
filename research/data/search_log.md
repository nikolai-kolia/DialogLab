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

## Расширенный поиск от 7 декабря 2026 года

Запросы выполнялись на русском и английском. Ниже записаны фактические формулировки, включая неудачные попытки. Переходы к проверенным файлам, публикациям и условиям отражены в [реестре](source_registry.csv), [ведомости доступа](S1_extended_access.md) и [отчёте](../../reports/stages/S1_extended.md).

### Площадки и смежные коммерческие задачи

- x01 · `корпус реальные диалоги интернет магазин онлайн чат консультант покупатель датасет LiveTex Jivo русский переписки датасет чаты клиентов`
- x01 · `Russian customer support ecommerce real multi-turn chats buyer seller data Russian online shopping conversations classifieds corpus Avito dialogue dataset MultiWOZ alternatives real`
- x02 · `датасет диалоги банковских клиентов операторов реальные разговоры русский соревнование хакатон страховка телеком звонки обращения дататон датасет русские диалоги оператор клиент`
- x02 · `Russian dataset bank client agent multi-turn conversations contact centre real transcripts shared task Russian customer support dialogue corpus banking telecom MTS Tinkoff competition`
- x03 · `телефонные разговоры запись реальные звонки такси диспетчер заказ пиццы доставка ресторан заказ диалоги датасет русский аудио корпус заказы звонки диалоги клиенты открытые`
- x03 · `Russian dialogue corpus travel agency hotel reservation restaurant booking real commercial telephone calls Russian language audio transcripts SPEECON Verbmobil Russian datasets CLARIN ELRA LDC`
- x04 · `научный корпус реальные консультации менеджер клиент телефонные разговоры автосалон страховая компания языкиознание речевые жанры приложение записи диалоги продаж репозиторий университет диссертация`
- x04 · `real Russian service encounters Russian sales conversations corpus retail interaction market negotiation recorded fieldwork Russian shopkeeper data supplementary files conversation analysis audio Zenodo OSF`
- x05 · `MTS RESON датасет аудио диалогов русский реальные переговоры RESON github huggingface оператор абонент реальные звонки T-ECD TBank source data authors GitHub`
- x05 · `олимпиада DANO банк переписки диалоги потенциальный клиент контакты телеком продажи "данные" диалог txt рубрика Тинькофф наборы данных переговоры`
- x06 · `NLP shared task Russian dialogue customer support ecommerce real conversations competition Multi-domain dialogue track RUSSE RuATD RuDialogEval Schema Guided Dialogue RusDialWoZ DSTC customer service Russian dataset GitHub`
- x06 · `Russian e-commerce chats customer live support dataset English Russian WMT chat translation English Russian authentic bilingual conversation IT domains Eng-Rus customer service WMT22 e-commerce`

Поиск по названию сегмента снова вывел на MaratDV. Страницы соревнования WMT привели к публичному GitHub, но в пяти языковых парах отсутствует русский. Банковские логи T-ECD хранят события, RESON изолирует речевые отрезки. Следующий проход перенесён с ASR на наблюдение реальных продавцов.

### Полевые записи, владельцы и звуковые архивы

- x07 · `Russian service encounters bookstore Julija Baranova recordings corpus marketplace "Russian" video dataset MPI archive seller counter sales bookstore Гренобль Финляндия "Вставляйте карточку" фрагменты аудио корпус продавец покупатель финляндия`
- x07 · `Russian service encounters shop counter recordings Russian requests offers corpus Finland St Petersburg conversation analysis Julija Baranova data archive shop requests MPI Language Archive consent`
- x08 · `реальные записи звонков продаж автосалон входящие звонки запись переговоров учебная коллекция звонков прослушать салоны автомобилей клиника недвижимость учебный архив записи разрешение`
- x08 · `входящие звонки кейс слушать примеры разговоров с клиентами недвижимость клиника стоматология запись звонков образование поступление консультации Calltouch CoMagic UIS аудио`
- x09 · `open source Russian buyer seller negotiation chat corpus Russian classifieds threads auction Russian banking support texts Kolesa Avito Юла открытый датасет чаты дататон датасет сообщения покупки недвижимость покупатель продавец`
- x09 · `переговоры заказчик поставщик вопросы ответы разъяснения тендер документация открытые данные ProZorro русские вопросы и ответы поставщиков лицензия открытые данные API продажи условия поставки русский язык`
- x10 · `"русском" датасет диалоги продажи маркетплейс интернет-магазин консультации покупателей диалоги консультант академические чаты Github Kaggle Zenodo OSF Figshare Dataset retail service Russian sale agreement sample files Russian customer chat tickets Avito RuRetail`
- x10 · `"Russian" sales call centre phone calls license academic sample real inbound agent recordings call centre transcribed free multilingual LDC ELRA OpenSLR banking booking Russian Russian telephony dialogue dataset archive Mendeley Zenodo`
- x11 · `site:github.com telephony Russian transcriptions calls заказ пицца russian calls audio training продаж звонков corpus data real csv dialog manager sales звонки обеды датасет входящие`
- x11 · `site:github.com customer support telegram russian yandex praktikum диалоги техподдержки клиентов реальные данные тексты входящие чаты клиент покупка чат менеджер датасет`
- x12 · `Russian e-commerce real online sales chat customer support on Twitter thoughtvector Russian language excluded English only chats Ozon Avito AliExpress real dialogues Russian customer seller negotiations multi-turn public corpus twitter ecommerce language subset`
- x12 · `русский книжный магазин касса видеозаписи «Вставляйте карточку» Пиирайнен Марш корпус сколько покупателей русские разговоры магазин продавщица записей доступ Helsinki Language Bank`
- x13 · `"образцы" "звонки" "датасет" речевая аналитика продажи "открыт" дата соревнование Альфа банк Альфа Банк AlfaHack Диалоги VK Авито Dialog Evaluation CAILA banking Russian dialogue direct dataset telecom`
- x13 · `Russian telephony transcript datasets academic licensed samples SpeechOcean Nexdata Russian spontaneous dialogue banking inbound telephone reservation insurance retail actual calls representative Axonlabs license noncommercial free sample Russian`
- x14 · `site:ncspeech.org "banking" Russian samples card recording license Russian banking calls sample download ASR fintech real`
- x14 · `"NCSpeech" Russian banking audio "Russian" call center github hugging face open sample research license CIS commercial calls`
- x15 · `site:zenodo.org Russian sales customer buyer seller dialogue Russian negotiation call center RU archived real conversations calls corpus for Russian speech sales OpenSLR openspeech conversations Zenodo Russian Marketplace dataset`
- x15 · `site:kaggle.com Russian customer support dialogue text Russian Wildberries Ozon question answer sales bank real conversations outcome dialogue Avito buyer seller Russian data chats dataset`

Найдено полевое исследование в магазине Ruslania. Отраслевые кейсы UIS и справка Авто.ру подтверждают практику записи, но публичный корпус там не установлен. GitHub позволил проверить типы файлов у Nexdata и WMT. Запрос x14 дал 409. Дальше проверялись первичные публикации, процедуры доступа и реальные переписки.

### Контроль происхождения и независимости

- x16 · `"customer support on twitter" Russian tweets thoughtvector preprocessing English selected dataset Russian tweets company response ru telecom questions покупка твиты техподдержка русский датасет Twitter Kaggle Russian customer service train`
- x16 · `open multimodal Russian dialogues online classifieds seller buyer forum Avito Yula переписки объявления корпус диалог объявление Диалог  данные лингвистическое исследование Авито  покупки полный текст переговоров`
- x17 · `site:zenodo.org OR site:osf.io OR site:dataverse.harvard.edu OR site:clarin.eu corpus Russian shop service encounter language buyer vendor Russian conversation market audio service Helsinki bookstore CLA data Russian`
- x17 · `заказ покупатель поставщик "уточните" "ответ" site:prozorro.gov.ua/ru/tender/ русский цена поставка вопросы и ответы тендер цена "Добрый день" условия поставки на русском`
- x18 · `"Ruslania" video conversations bookstore corpus Kaikkonen data repository download recordings transcripts "Ruslania" Kielipankki language bank Finland`
- x18 · `"Вставляйте карточку" Кайкконен полный текст приложение диалог продавец покупатель Руслания видео разговоры Kaikkonen Helda kirjasto 58`
- x19 · `"ncspeech.org" Russian Banking sample license corpus audio access bank calls transcripts NC Speech banking and insurance dataset supplier samples academic`
- x19 · `"real" call center "Russian" "samples" dataset multilingual open commercial support Russian sample research audio academic free large "Russian" insurance call sample ASR`
- x20 · `"Добрый день" site:prozorro.gov.ua/tender "доставки" "Відповідь" поставка оплата русский`
- x20 · `site:standard.open-contracting.org Ukraine ProZorro questions answers documentation public tender data licensing CC BY open contracting Ukraine question author answer API OCDS`
- x21 · `датасет диалоги продажи менеджера распознавание продаж исследование лингвистика работа диалоги покупатель продавец Авито интернет-коммуникация диалог объявление корпус примеры приложения "Авито" речевые стратегии торг`
- x21 · `аудиозаписи переговоры продажи автомобили недвижимость холодный звонок "реальные звонки" "слушать" запись отдела продаж академическая коллекция звонков скачать данные для исследований холодный звонок архив звонки Бизнес Молодость`

Уточнены автор и название исследования Ruslania. Найдено коммерческое описание аудита переписок Авито. Обзор зарубежных сервисных чатов и датасетов банка не дал подтверждения новой независимой русской аудиовыборки. Поиск уточнён по номерам дел, идентификаторам и источникам согласия.

### Закупочные вопросы и повторный поиск отдельных файлов

- x22 · `"Добрый день" "доставки" "Відповідь" тендер UA-2017 закупка вопросы доставка поставщик задать вопрос срок "Добрый день" поставки zakupki.prom.ua`
- x23 · `"Добрый день" "уточните" site:prozorro.gov.ua/tender/UA-2019- закупка аналог`
- x24 · `open contracting data registry Ukraine Prozorro bulk JSON OCID questions enquiries answer text OCDS Ukraine bulk data criminal? procurement open data license published under terms Open Contracting enquries Ukraine data registry`
- x25 · `AxonData русские звонки альтернативные файлы автор sample Russian call center sales аудио academic sample download file official Axonlabs data GitHub Hugging Face call center russian sample academic free  InfoBay MaratDV contact academic sample data use free`
- x26 · `"open_stt" "asr_calls_2_val" file path speaker call transcript Hugging Face dataset viewer Russian phone grouping utterance id Russian ASR "asr_public_phone_calls_2" sample text rows HuggingFace`
- x27 · `site:prozorro.gov.ua/tender/ 2017 "Добрый день" "Ответ" вопрос товар условия поставки`
- x27 · `сайт закупки Prozorro вопрос ответ русский «Добрый день» «Уважаемый» тендер 2018 условия аналог товара вопрос ответ разъяснение участника`

В выдаче закупок преобладают справочные и процедурные ответы. Для релиза Prozorro агрегатор OCP прямо сообщает об отсутствии заявленной издателем лицензии. Удалось найти отдельные документы о разъяснениях тендеров, но не выборку русских торговых переговоров с разрешённым повторным использованием. x23 пуст, x25 и x26 дали 409. По AxonData использованы каталог и переходы по ссылкам автора, затем точные идентификаторы.

### Проверка первичных доказательств и цепочек публикаций

- x28 · `корпус Один речевой день ОРД русский диалоги продавец в магазине покупатель информант продавец звук фрагменты доступ к корпусу кафедра СПбГУ`
- x28 · `спонтанная русская речь корпус «в магазине» продавец покупатель аудио разговоры ОРД Звуковой корпус русского языка четыре продавца записи архив повседневной речи`
- x29 · `Kaikkonen Вставляйте карточку Helda repository Suvi Kaikkonen card imperatives bookstore Helsinki thesis link URN Kirjakauppa Ruslania data pdf`
- x29 · `книжный магазин «Вставляйте карточку» «пример» работа русский Кайкконен pdf диалог карточку`
- x30 · `"1735547939.459048" ".docx" Kaggle AxonData "Call center data samples RU"`
- x30 · `"1756465406.16342" "docx" huggingface AxonData RU pharma file`

Проверены ОРД, §4 и приложение 2 работы Kaikkonen, исходные файлы в GitHub и повторяющиеся ID AxonData. В каталогах появились новые материалы по произношению и частные каналы получения чатов, но не новая открытая партия полных целевых разговоров. Дальше больший прирост возможен через разрешённую выдачу владельцем.

Контроль по первичным страницам после поисковых запросов включал русскую и многоязычную папки AxonData, DOCX-витрину, два открытых Git LFS pointer и карточки MP3, GitHub-ревизии InfoBay, MaratDV, Nexdata и WMT24, карточки нескольких товаров WB, отдельный кейс агентства, полный текст о «Руслании» и форму согласия. Два хеша MP3 совпали между изданиями. Вариант источника HELDA показал проверку доступа. Для чтения использована полная копия той же работы, библиографические сведения сверены с записью университета. У Jivo проверены тарифы и лимиты экспорта. У Excella проверена воронка до подключения бота. [Файловые доказательства](extended_sample_checks.json) · [Прямые ссылки](S1_extended_access.md)
