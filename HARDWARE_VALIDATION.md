# Проверка на реальном оборудовании

## Скорость через Яндекс Интернетометр

Для `core/speedtest.py` проверить на Huawei с работающим LTE: на Windows по кабелю и на Android по Wi-Fi с включённой мобильной передачей данных. Запустить «Скорость», записать приём и отдачу, повторить на том же устройстве в официальном Интернетометре. Короткий тест ограничивает объём данных, поэтому цифры могут отличаться. На Android отключить Wi-Fi во время замера: тест должен остановиться с ошибкой, без перехода на SIM телефона. На Windows проверить также со вторым сетевым адаптером и VPN. Проверить отмену, отключение сессии и повторный запуск.

Hua4GMon 1.4.0 разработан и проверен без физического роутера и телефона:
логика покрыта тестами на симуляторе модема и на поддельном HTTP-роутере,
с которым работает настоящая huawei-lte-api. Ниже — всё, что
зависит от конкретной прошивки или устройства и должно быть подтверждено
на железе. В коде такие места помечены комментарием
`Hardware validation required`; тест `tests/test_project.py` следит, чтобы
каждое из них было описано здесь.

**Как проверить и сообщить результат.** Подключитесь к роутеру, пройдите
пункт, затем сохраните диагностику (Windows: «Сеть» → «🧾 Сохранить
диагностику»; Android: «Сеть» → «Скопировать диагностику») и
приложите её к issue с моделью и версией прошивки. Личные номера,
MAC-, IP- и DNS-адреса в диагностике уже замаскированы.

## Сводка

| № | Модуль | Функция | Что подтвердить | Важность |
| --: | :-- | :-- | :-- | :-- |
| 1 | `core/rf.py` | `detect_ca` | коды агрегации 101 / 1011 | высокая |
| 2 | `core/band_lock.py` | `verify` | запись Band Lock и перечитывание | высокая |
| 3 | `core/parsers.py` | `parse_supported_bands` | список бэндов модема | высокая |
| 4 | `core/router.py` | `reattach` | переподключение мобильной связи | высокая |
| 5 | `core/router.py` | `read_antenna` | чтение режима антенны | средняя |
| 6 | `core/rf.py` | `mimo_status` | CQI двух потоков | средняя |
| 7 | `core/parsers.py` | `parse_pusch_power` | формат мощности передатчика | средняя |
| 8 | `core/discovery.py` | `probe_huawei` | автопоиск роутера | средняя |
| 9 | `core/whitelist.py` | `probe_host` | белые списки на SIM оператора | средняя |
| 10 | `core/rf.py` | `classify_rat` | 5G NSA / SA | 5G-модемы |
| 11 | `core/models.py` | `_NR_KEYS` | имена NR-полей | 5G-модемы |
| 12 | `core/band_lock.py` | `modem_supports_5g` | коды режимов 5G | 5G-модемы |
| 13 | `main.py` | `enable_dpi_awareness` | масштаб 125–200 %, два монитора | Windows |
| 14 | `main.py` | `close_splash` | заставка и время запуска на слабом ноутбуке | Windows |
| 15 | `android_main.py` | `set_keep_screen_on` | экран не гаснет при мониторинге | Android |
| 16 | `android_main.py` | `ToneBeeper` | звук-парктроник | Android |
| 17 | `android_main.py` | `_on_keyboard` | кнопка и жест «Назад» | Android |
| 18 | `android_main.py` | `copy_diagnostics` | буфер обмена | Android |
| 19–28 | сборка и прочее | — | см. раздел «Сборка и прочие проверки» | — |

---

## Роутер: LTE

### 1. `detect_ca` — агрегация несущих
- **Модуль:** `core/rf.py`
- **Реализовано:** агрегация определяется по `monitoring/status →
  CurrentNetworkTypeEx`: `1011` — LTE+ (CA), `101` — LTE без CA. Если
  роутер сообщает «без CA», лишние номера из поля `band` отбрасываются.
  Без этого поля — по числу распознанных бэндов.
- **Проверить:** зафиксировать два бэнда, которые оператор агрегирует
  (например, B3 + B1), затем только один.
- **Ожидается:** в первом случае «Агрегация (CA): Активна» и технология
  «LTE+ (CA)», во втором — «Нет» и «LTE». Значение CurrentNetworkTypeEx
  видно в диагностике (`monitoring_status`).
- **Оборудование:** Huawei B636-336, B535-232, B818-263.

### 2. `verify` — запись Band Lock
- **Модуль:** `core/band_lock.py` (запись — `RouterSession.apply_plan`
  в `core/router.py`)
- **Реализовано:** перед записью читается `net/net-mode`; меняется
  только `LTEBand`, `NetworkBand` (2G/3G) сохраняется; режим сети —
  «только 4G» для LTE-модемов. После записи настройки перечитываются и
  сверяются. «Все бэнды (AUTO)» засчитывается, даже если прошивка
  сохраняет маску поддерживаемых бэндов вместо `7FFFFFFFFFFFFFFF`.
  Если `net/net-mode` перед записью не прочитался, берутся настройки,
  прочитанные при подключении; если их нет — запись отменяется с
  сообщением, модем не меняется.
- **Проверить:** «Применить Band Lock» с одним бэндом → «Все бэнды
  (AUTO)» → «Вернуть как было». Сравнить с веб-интерфейсом роутера.
- **Ожидается:** после каждого шага — зелёное сообщение, строка «Сейчас
  на модеме» совпадает с веб-интерфейсом; настройки 2G/3G не изменились;
  «Вернуть как было» возвращает исходные настройки. Ни в одном случае
  режим сети и 2G/3G не сбрасываются на значения по умолчанию.
- **Оборудование:** B636-336, B535-232, E3372h.

### 3. `parse_supported_bands` — бэнды модема
- **Модуль:** `core/parsers.py`
- **Реализовано:** из `net/net-mode-list → LTEBandList` объединяются биты
  всех элементов (кроме «все бэнды») и номера из имён вида `LTE BC3`.
  Формат различается между прошивками: элемент на бэнд или группы.
- **Проверить:** экран «Сеть» — список бэндов для Band Lock.
- **Ожидается:** в списке ровно бэнды, которые поддерживает модем по
  спецификации; бэнды из эфира — первыми.
- **Оборудование:** B636-336, B535-232, E3372h, B818-263.

### 4. `reattach` — переподключение мобильной связи
- **Модуль:** `core/router.py` (`RouterSession.reattach`)
- **Реализовано:** `dialup/mobile-dataswitch` 0 → пауза 3 с → 1 (до трёх
  попыток включения). Если приложение закрыли в паузе, `close()` включает
  данные обратно.
- **Проверить:** «Переподключить связь» (экран «Сеть») во время мониторинга.
- **Ожидается:** интернет пропадает примерно на 5–10 секунд и
  возвращается; мобильные данные в веб-интерфейсе включены; модем может
  выбрать другую соту (событие смены соты на мониторе).
- **Оборудование:** B636-336, B535-232.

### 5. `read_antenna` — режим антенны
- **Модуль:** `core/router.py`
- **Реализовано:** по очереди `get_antenna_settings`, `antenna_type`,
  `antenna_status`, `antenna_set_type`; берётся первый ответ с кодом 0–3.
  Какой геттер ответил, пишется в лог (при запуске из исходников:
  `python main.py --verbose`; у оконного .exe консоли нет).
- **Проверить:** выбрать «Внешняя» → «Применить», затем переподключиться.
- **Ожидается:** сообщение «Тип антенны изменён», после переподключения
  в списке стоит «Внешняя».
- **Оборудование:** B636-336, B535-232, B315s-22.

### 6. `mimo_status` — CQI и ранг MIMO
- Сравнить CQI0/CQI1 и TM с веб-интерфейсом B636-336. Отсутствие второго CQI сохраняется как отсутствие данных.
- На 5G CPE сопоставить число потоков NR с полем `nrrank`. Для LTE открыть «Состояние» (Windows) или «Информация» (Android). Сопоставить RI при скачивании и в простое с ответом `GET /api/device/ri` в диагностике (`device_ri.ri`) и веб-интерфейсом. Проверить смену соты, отключение сети и прошивку без RI. При отсутствии значения старый ранг не должен сохраняться.
- Для `android_probe_connection` проверить телефон с работающей SIM и Wi-Fi роутера без интернета. После отключения интернета у роутера внешние цели должны стать недоступными даже при доступности через SIM. Повторить с VPN.

### 7. `parse_pusch_power` — мощность передатчика
- **Модуль:** `core/parsers.py`
- **Реализовано:** число после `PPusch:` в поле `txpower`, иначе первое
  число строки. ≥ 20 dBm — «на пределе», ≥ 15 dBm — «повышенная».
- **Проверить:** «Состояние» → «Мощность передатчика» при слабом и
  сильном сигнале.
- **Ожидается:** значение совпадает с веб-интерфейсом; при слабом сигнале
  мощность растёт.
- **Оборудование:** B636-336, B535-232.

### 8. `probe_huawei` — автопоиск
- **Модуль:** `core/discovery.py`
- **Реализовано:** параллельный GET `/api/webserver/SesTokInfo` (или
  `/api/webserver/token`) без входа по типовым адресам; модель — из
  `/api/device/basic_information`.
- **Проверить:** «Найти роутер» с подключённым Wi-Fi роутера.
- **Ожидается:** в поле IP подставлен адрес роутера, показана модель.
- **Оборудование:** B636-336 (192.168.8.1), B315s-22 (192.168.1.1).

### 9. `probe_host` — белые списки
- **Модуль:** `core/whitelist.py`
- **Реализовано:** TCP и TLS-рукопожатие с SNI (сертификат не
  проверяется). «Доступен» = рукопожатие завершено; TCP без TLS — признак
  фильтрации по имени сайта.
- **Проверить:** на SIM оператора с включённым режимом белых списков и
  без него.
- **Ожидается:** с фильтрацией — «⚠ Вероятна фильтрация»; без —
  «Белые списки ВЫКЛЮЧЕНЫ».
- **Оборудование:** любой роутер, SIM операторов РФ.

## Роутер: 5G

### 10. `classify_rat` — 5G NSA / SA
- **Модуль:** `core/rf.py`
- **Реализовано:** есть NR-метрики и LTE-метрики — «5G NSA»; только
  NR — «5G SA». Коды CurrentNetworkTypeEx для 5G не используются: они
  различаются между прошивками.
- **Проверить:** 5G CPE в зоне 5G (NSA и, если есть, SA).
- **Ожидается:** строка вышки и «Технология» показывают 5G NSA / SA; при
  уходе в LTE — «LTE».
- **Оборудование:** 5G CPE Pro 2 (H122-373), 5G CPE Pro (H112-372),
  5G CPE 5 (H155-381).

### 11. `_NR_KEYS` — имена полей NR
- **Модуль:** `core/models.py`
- **Реализовано:** перебор вариантов `nrrsrp` / `nr_rsrp` / `NrRsrp`,
  `nrsinr`, `nrrsrq`, `nrearfcn`, `nrpci`, `nrdlbandwidth`, `nrcellid`.
- **Проверить:** в диагностике (`device_signal`) — какие NR-поля отдаёт
  модем.
- **Ожидается:** на вкладке «Вышка» строка «5G NR» с RSRP / SINR; в
  списке графиков появились `nr_sinr` и `nr_rsrp`. Если поля названы
  иначе — добавить имя в `_NR_KEYS`.
- **Оборудование:** 5G CPE (см. п. 10).

### 12. `modem_supports_5g` — режимы 5G
- **Модуль:** `core/band_lock.py`
- **Реализовано:** модем считается 5G, если в `net-mode-list →
  AccessList` есть код с `08`. Тогда Band Lock не переводит сеть в
  «только 4G» и не выключает 5G. Если список режимов не прочитался при
  подключении, он перечитывается перед записью; пока он неизвестен, режим
  сети не меняется.
- **Проверить:** Band Lock на 5G CPE.
- **Ожидается:** в подтверждении нет строки «Режим сети будет «только
  4G»»; после записи 5G продолжает работать.
- **Оборудование:** 5G CPE (см. п. 10).

## Windows

### 13. `enable_dpi_awareness` — масштаб экрана
- **Модуль:** `main.py`
- **Реализовано:** System-DPI-aware до создания окна; размеры и отступы
  масштабируются по реальному DPI; переносы строк — по ширине окна.
- **Проверить:** масштаб 125 %, 150 %, 200 %; два монитора с разным
  масштабом; крышный режим (F11) на втором мониторе.
- **Ожидается:** текст чёткий, ничего не обрезано; крышный режим
  открывается на том мониторе, где окно.
- **Оборудование:** Windows 10 / 11, ноутбук 1920×1080 при 150 % и
  внешний монитор при 100 %.

### 14. `close_splash` — запуск .exe и заставка
- **Модуль:** `main.py` (сборка — `packaging/windows.spec`,
  `packaging/splash_rthook.py`, `tools/bundle_filter.py`)
- **Реализовано:** один .exe. При каждом запуске он распаковывается во
  временную папку, и антивирус проверяет распакованные файлы — из сборки
  убрано всё, что программа не загружает, поэтому файлов в разы меньше.
  Заставка появляется, как только .exe начал работать, и показывает ход
  запуска: «Распаковка…», имена файлов, «Загрузка программы…»,
  «Построение окна…»; программа закрывает её, когда окно готово. CI
  запускает собранный .exe с `--self-test` и пишет время в Summary задачи.
  С версии 1.4.1 .exe собирается на Python 3.14 (было 3.13).
- **Проверить:** засечь время от двойного щелчка до окна, первый и
  повторный запуск, на ноутбуках с разными антивирусами (Защитник Windows,
  F-Secure, Kaspersky); выполнить
  `Hua4GMon-vX.Y.Z.exe --self-test отчёт.txt`.
- **Ожидается:** заставка видна до появления окна и исчезает вместе с ним,
  строка внизу меняется по этапам; в отчёте `OK`, версия huawei-lte-api
  совпадает с указанной в `requirements.txt`. Время до появления заставки определяет антивирус — Windows
  не запускает .exe, пока он его не проверит, и в это время программа
  ничего показать не может.
- **Оборудование:** Windows 10 / 11, двухъядерный ноутбук с HDD или
  медленным eMMC.

## Android

### 15. `set_keep_screen_on` — экран во время мониторинга
- **Модуль:** `android_main.py`
- **Реализовано:** флаг окна `FLAG_KEEP_SCREEN_ON` при подключении,
  снятие при отключении. Разрешение `WAKE_LOCK` не нужно; в фоне флаг
  не действует.
- **Проверить:** оставить монитор на время дольше тайм-аута экрана; затем
  отключиться.
- **Ожидается:** во время мониторинга экран не гаснет; после отключения
  гаснет по обычному тайм-ауту.
- **Оборудование:** Android 11–16.

### 16. `ToneBeeper` — звук-парктроник
- **Модуль:** `android_main.py`
- **Реализовано:** `android.media.AudioTrack` (громкость медиа);
  сигналы тем выше и чаще, чем ближе значение к пику.
- **Проверить:** «♪ Звук» и поворот антенны; свернуть приложение;
  выключить и включить роутер при включённом звуке.
- **Ожидается:** у пика сигналы становятся выше и чаще; в фоне звук
  прекращается; без связи звук молчит и сам возобновляется после
  переподключения.
- **Оборудование:** Android 11–16.

### 17. `_on_keyboard` — «Назад»
- **Модуль:** `android_main.py`
- **Реализовано:** «Инфо» / «Сеть» → монитор; на мониторе первое
  нажатие — подсказка, второе в течение 2 с — отключение; открытый
  диалог закрывается сам. targetSdk 33 — предиктивный жест не включён,
  приложение получает обычное событие «Назад».
- **Проверить:** кнопка и жест «Назад» на всех экранах.
- **Ожидается:** поведение как описано; приложение не закрывается
  случайно с монитора.
- **Оборудование:** Android 13–16 (жесты), Android 11 (кнопки).

### 18. `copy_diagnostics` — буфер обмена
- **Модуль:** `android_main.py`
- **Реализовано:** JSON диагностики копируется через `kivy.core.clipboard`.
- **Проверить:** «Скопировать диагностику» и вставить в мессенджер.
- **Ожидается:** вставляется полный JSON с замаскированными номерами.
  В нём (и в файле диагностики Windows) нет открытых MAC-, IP- и
  DNS-адресов — у разных моделей эти поля называются по-разному; если
  найдёте открытый адрес, сообщите имя поля.
- **Оборудование:** Android 12–16.

## Сборка и прочие проверки

19. **Подпись APK** (`.github/workflows/build-android.yml`). После
    добавления секретов `ANDROID_*` первая сборка должна показать в логе
    `apksigner verify --print-certs` сертификат вашего ключа. Следующая
    версия ставится поверх без удаления.
20. **Buildozer 1.6.0** (задача `canary`, раз в неделю). Если она
    зелёная, проверить пробный APK с p4a v2026.05.09 на обеих ABI,
    вход в модем, запуск с размером страницы 16 КБ и возврат из фона.
21. **Android 11–16** — установка APK, первый запуск, работа в
    портретной ориентации, поднятие клавиатуры над полем пароля
    (`softinput_mode = below_target`). targetSdk 33: принудительный
    edge-to-edge Android 15+ не включается. NDK 25b не выравнивает
    библиотеки под страницы памяти 16 КБ: на таких устройствах (часть
    Android 15+) APK может не запуститься — сообщить модель.
22. **Перезагрузка роутера** (`SessionWorker`): реальный B636
    перезагружается 1–2 минуты. Ожидается: «Нет связи с роутером —
    переподключаюсь…», затем автоматическое подключение без действий
    пользователя.
23. **Граничные значения** (`extract_number`): при очень сильном или
    слабом сигнале часть прошивок отдаёт `>=-44dBm` / `<-140dBm`.
    Ожидается: число отображается, без «-».
24. **`rrc_status`, `month_statistics`**: поля есть не у всех моделей.
    Ожидается: если модель их не отдаёт — прочерк, без ошибок и без
    повторных запросов.
25. **Символы в подписях Android** (эмулятор или телефон). Kivy берёт
    символы только из встроенных шрифтов DejaVu Sans (обычный и
    жирный); тест `test_android_text_fits_bundled_font` проверяет, что
    все подписи есть в обоих. Проверить: нижняя панель («♪ Звук», «⟲ Пики», «☰ Меню»),
    меню («ℹ Информация», «⚙ Сеть», «☀ Солнце», «⏏ Отключиться»),
    строку «ДЕМО · азимут», экран «Сеть» (кнопки управления роутером,
    результат белых списков «✔ / ✘») на русском и английском.
    Ожидается: нигде нет квадратов вместо символов.
26. **Скачивание .exe браузером** (собственный загрузчик PyInstaller,
    `tools/bootloader_check.py`). Скачать релизный .exe в Chrome и Edge,
    проверить на [VirusTotal](https://www.virustotal.com/). Ожидается:
    браузер не блокирует файл как опасный, срабатываний единицы. Если
    блокирует — сообщить о ложном срабатывании (ссылки в README, раздел
    «Для разработчиков»); радикальное решение — подпись кода.
27. **Горячие клавиши Windows** (`_on_ctrl_key`, Windows 10 / 11).
    Клавиша определяется по коду (VK_R, VK_M), а не по символу раскладки.
    Проверить Ctrl+R и Ctrl+M в английской и русской раскладке, с Caps
    Lock и с курсором в поле IP. Ожидается: пики сбрасываются, звук
    включается и выключается; в поле ввода ничего не печатается.
28. **Модуляция DL / UL** (`format_modulation`). В диагностике
    (`device_signal`) посмотреть формат полей `dl_mcs` / `ul_mcs`.
    Ожидается: со строкой вида `…:27@256QAM` — «256QAM (MCS 27)»; без
    `@QAM` (`mcsDownCarrier1Code0:27 …`) — «MCS 26/27», модуляция не
    угадывается. Прислать формат, если строка «Модуляция» пустая.

### Android: `PinchGraph` — жесты на полноэкранном графике

`android_main.py`: щипок меняет обе оси вокруг середины пальцев, перетаскивание
двигает участок графика, «Авто» возвращает последние данные и автомасштаб.
Логика и события касаний проверяются без телефона, включая поворот Scatter
на 90°. На Android-телефоне проверить разведение/сведение двух пальцев,
перемещение, отпускание одного пальца, закрытие во время касания и «Авто».
Ожидается плавный масштаб без поворота интерфейса и без залипших касаний.
Модель: любой поддерживаемый Android-телефон; физическая проверка ожидается.


## Registration and network survey (Beta)

- **core (both):** models.build_snapshot, router.RouterSession.fetch, state.SignalState.
  Validate on B636-336 and other HiLink firmware: home network, roaming/MVNO,
  loss of service, foreign PLMN/limited service, SIM removal, data disabled, APN failure,
  reconnect and band changes. Capture diagnostics for each state.
  Expected: only confirmed normal service (ServiceStatus=2, or ConnectionStatus=901
  when ServiceStatus is absent) admits serving metrics. Explicit no/limited service
  and invalid SIM override connection status. Unknown codes, unavailable status,
  changing status and conflicting PLMNs remain unconfirmed. A connected mobile
  bearer is not proof of public internet reachability. No operator-name/SIM whitelist.
- **core (both):** scanner.Survey, RouterSession.discover_networks.
  Hardware validation required: neighbouring cell schemas and PLMN search support
  on each model/firmware. During capture, cell-info is read at most once per five
  seconds (unsupported responses disable subsequent periodic attempts in that session).
  Active operator discovery is explicit, uses bounded timeouts, does not change bands
  or operator selection, and may interrupt data. Test slow responses, busy/unsupported
  endpoints, stop during search and disconnect while a request is pending.
  Unknown cell-info formats are not guessed. Existing diagnostics include raw cell-info.
  Results are observations, not an exhaustive census of towers; no inferred neighbour
  PLMN, Cell ID, registration or throughput. Partial identities are clearly labelled.
- **UI: Windows + Android:** reproduce video gChUEm20RzY, 17:25: strong Motive
  signal while Huawei shows no service. Expected: main/roof metrics are blank,
  warning is visible, sound is silent, working peaks/top cells are unaffected;
  survey may retain that signal separately. On recovery, working metrics resume.
  Verify Android portrait/landscape, sunlight theme, long operator names and copy;
  Windows roof display, CSV export and long lists. Survey is labelled Beta.


## Offline Wi-Fi and radio details (post 1.4.3)

- core/local_transport.py: `bind_android_socket`. Android API 24+: only router TCP sockets are bound with android_setsocknetwork to the Wi-Fi/Ethernet network containing its IPv4 address. Check with mobile data on/off, no SIM in router, disabled WAN, reconnect and two simultaneous local interfaces. Expected: login and monitoring work without WAN; unrelated traffic is not rebound. Multiple matching local networks fail explicitly rather than choosing arbitrarily.
- core/router.py: `_extra_cell_sources`. GET device/nbrcellinfo and device/seccellinfo during scanner collection only, bounded timeout, unsupported endpoints remembered. Diagnostics retain masked raw responses. Verify schemas on B636 HarmonyOS 4.0.0.1. Unknown packed vendor formats are not interpreted as serving cells.
- NR rank: device/signal.nrrank is documented by https://github.com/yuan-666/cpemanager/blob/main/docs/API_REFERENCE.md . Range 1..8 only; no rank inferred from TM/CQI. LTE RI uses optional GET /api/device/ri (reported for H168-383 in [cpe-dash](https://github.com/cky008/cpe-dash/blob/main/docs/dev/protocol.md)). B636-336 support is not hardware-verified. RI is a rank indicator, not a count of physical antennas or a guarantee of scheduled layers.
- LTE carrier descriptions: distinct bandwidth@EARFCN(Band) components preserve B7+B7. Validate against the web UI under traffic and idle; no neighbour is promoted to an active carrier.
- Sources for read-only additional endpoints: https://pkg.go.dev/github.com/lvcdy/huawei-lte-api-go/api ; Android socket binding: https://developer.android.com/ndk/reference/group/networking .
