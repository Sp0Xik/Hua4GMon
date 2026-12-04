<div align="center">

<img src="assets/icon-512.png" width="112" alt="">

# Hua4GMon

**Наведение LTE/5G-антенн для роутеров Huawei**<br>
Крутите антенну — программа в реальном времени покажет, стало лучше или хуже

[![Windows 10/11 — скачать .exe](https://img.shields.io/badge/Windows_10%2F11-%D1%81%D0%BA%D0%B0%D1%87%D0%B0%D1%82%D1%8C_.exe-0078D4?style=for-the-badge&logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZmlsbD0iI2ZmZiIgZD0iTTAgMGgxMS40djExLjRIMHpNMTIuNiAwSDI0djExLjRIMTIuNnpNMCAxMi42aDExLjRWMjRIMHpNMTIuNiAxMi42SDI0VjI0SDEyLjZ6Ii8+PC9zdmc+)](https://github.com/Sp0Xik/Hua4GMon/releases/latest)
[![Android 7–16 — скачать APK](https://img.shields.io/badge/Android_7%E2%80%9316-%D1%81%D0%BA%D0%B0%D1%87%D0%B0%D1%82%D1%8C_APK-3DDC84?style=for-the-badge&logo=android&logoColor=white)](https://github.com/Sp0Xik/Hua4GMon/releases/latest)

[![Release](https://img.shields.io/github/v/release/Sp0Xik/Hua4GMon)](https://github.com/Sp0Xik/Hua4GMon/releases)
[![Downloads](https://img.shields.io/github/downloads/Sp0Xik/Hua4GMon/total)](https://github.com/Sp0Xik/Hua4GMon/releases)
[![CI](https://github.com/Sp0Xik/Hua4GMon/actions/workflows/build.yml/badge.svg)](https://github.com/Sp0Xik/Hua4GMon/actions/workflows/build.yml)
[![Android APK](https://github.com/Sp0Xik/Hua4GMon/actions/workflows/build-android.yml/badge.svg?event=push)](https://github.com/Sp0Xik/Hua4GMon/actions/workflows/build-android.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

<img src="docs/images/windows-monitor.png" width="860" alt="Hua4GMon в тестовом режиме: монитор Windows">

</div>

Бесплатный инструмент для **монтажников антенн** и всех, кто сам ставит
внешнюю MIMO-антенну к роутеру или модему Huawei (B315, B525, B535, B628,
B636, B818, E3372 и совместимых). Показывает в реальном времени, как
меняется сигнал при повороте антенны, к какой вышке и соте вы
подключены, и помогает зафиксировать лучший результат.

Один репозиторий — **две платформы**: портативный `.exe` для Windows и
APK для Android. Вся логика (опрос роутера, разбор данных, оценка сигнала,
Band Lock, переводы) — в общем пакете `core/`, одинаковом для обеих версий.

> **English.** Hua4GMon is a free antenna-alignment monitor for Huawei
> LTE/5G routers and modems (HiLink API via
> [huawei-lte-api](https://github.com/Salamek/huawei-lte-api)): live
> RSRP/SINR/RSRQ with session peak and "Δ to peak", audio
> "parking sensor", serving cell / eNodeB / band / carrier aggregation info,
> safe Band Lock with read-back and one-click restore, antenna switching,
> mobile-data reattach and a demo mode without a router. Portable Windows
> `.exe` and Android APK are on the
> [Releases](https://github.com/Sp0Xik/Hua4GMon/releases) page; the
> interface is available in Russian and English.

## 🎯 Как пользоваться

<table>
<tr>
<td width="300" align="center">
<img src="docs/images/android-metric.png" width="280" alt="Полноэкранный SINR на Android с Band и Cell ID">
<br><sub>Касание плитки открывает показатель на весь экран.<br>Коснитесь экрана ещё раз, чтобы вернуться.</sub>
</td>
<td valign="top">

1. **Подключитесь.** Компьютер или телефон — к Wi-Fi (или USB) роутера.
   Нажмите **«Найти роутер»** или введите IP (обычно `192.168.8.1`),
   введите пароль веб-интерфейса модема. Без роутера — **«Тестовый режим»**.
2. **Крутите антенну** по графику и «Δ до пика». Удобнее всего — по
   SINR: он лучше всего показывает, насколько чисто антенна «видит»
   нужную вышку. Включите звук, чтобы не смотреть на экран.
3. **Закрепите результат.** На экране **«Сеть»** нажмите «Отметить
   текущие» → «Применить Band Lock», если нужно закрепиться на бэнде.
   Если что-то пошло не так — «Вернуть как было».
4. **«Переподключить связь»** помогает модему заново выбрать соту после
   поворота антенны.

</td>
</tr>
</table>

Горячие клавиши Windows: **F11** — крышный режим, **Ctrl+R** — сбросить
пики, **Ctrl+M** — звук (работают и в русской раскладке). Параметры
командной строки: `--ip`, `--password` (автоподключение), `--demo`,
`--self-test`. У .exe нет консоли, поэтому `--verbose` (подробный лог) и
`--version` выводят текст только при запуске из исходников
(`python main.py`).

## ✨ Возможности

<table>
<tr>
<td width="50%" valign="top">

### 📡 Наведение антенны

- Крупные RSRP / SINR / RSRQ / RSSI с оценкой, пиком сессии и
  **«Δ до пика»** — сколько дБ не хватает до лучшего положения.
- Когда роутер не сообщает поддерживаемые LTE-бэнды, список использует диапазоны РФ/СНГ и наблюдаемые бэнды. Распознавание по EARFCN и возможность записи диапазона в 63-битную маску Band Lock различаются.
- Ранг MIMO NR отображается как число потоков по полю `nrrank`. TM и CQI показаны отдельно. Для LTE при отсутствии подтверждённого ранга выводится «Нет подтверждённых данных».
- **Звук при наведении.** Чем ближе выбранный показатель к пику, тем выше тон. На Android сигналы также звучат чаще. Переменная высота тона на Android добавлена в версии в разработке.
- **LTE и 5G NR на одном графике** для RSRP, RSRQ и SINR: общая временная
  шкала, отдельные подписи и цвета; пропуски данных остаются разрывами.
  Пик и звуковое наведение относятся к выбранной метрике.
- График с линией пика и признаком «нет свежих данных». Во весь экран —
  на Windows кнопки «Время −/+», «Уровень −/+», на Android щипок
  пальцами и перемещение. «Авто» возвращает исходный вид; доступны последние 120
  измерений, масштаб сохраняется при обновлении показаний.
- Советы по текущим метрикам: помехи, слабый сигнал, загруженная сота,
  высокая мощность передачи модема.
- **Крышный режим** (Windows, F11) и режим **«Солнце»** с высоким
  контрастом (Android).

</td>
<td width="50%" valign="top">

<img src="docs/images/windows-roof.png" alt="Крышный режим Windows">
<p align="center"><sub>Крышный режим (F11): цифры видно с расстояния</sub></p>

</td>
</tr>
<tr>
<td width="50%" valign="top">

<img src="docs/images/windows-tower.png" alt="Вкладка «Вышка»: параметры соты и лучшие соты за сессию">
<p align="center"><sub>«Вышка»: параметры соты и лучшие соты за сессию</sub></p>

</td>
<td width="50%" valign="top">

### 🗼 Вышка и сота

- Оператор, технология (LTE / LTE+ CA / 5G NSA / 5G SA), бэнд и
  **частота DL по EARFCN**, полный десятичный **Cell ID (ECI)**, PCI,
  eNodeB и локальный сектор, TAC, ширина канала.
- Агрегация несущих по данным роутера, 5G NR-метрики.
- **События смены соты** и таблица **лучших сот за сессию** с оператором:
  сохраняется при смене соты, Band Lock и перезагрузке роутера (в том
  числе с заменой SIM-карты), поэтому бэнды и операторы можно сравнить.
- CQI и состояние потоков MIMO, модуляция DL/UL, мощность передатчика.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🎛️ Настройка роутера

Всё — через официальный веб-API роутера.

- **Band Lock** по списку бэндов, которые поддерживает ваш модем;
  бэнды, замеченные в эфире, — первыми; «Отметить текущие» одной кнопкой.
- Перед записью программа читает текущие настройки и меняет **только
  LTE-бэнды**; после записи перечитывает и сверяет. Кнопка **«Вернуть как
  было»** восстанавливает настройки, прочитанные при подключении.
- Предупреждение, если выбор отключит текущий бэнд или агрегацию.
- Переключение антенн (авто / внутренняя / внешняя / смешанная).
- **Переподключение мобильной связи** без перезагрузки выключает и
  включает мобильные данные. Интернет временно пропадёт; смена соты
  и улучшение сигнала не гарантируются. Перезагрузка роутера с автоматическим
  переподключением программы.

</td>
<td width="50%" valign="top">

<img src="docs/images/windows-network.png" alt="Вкладка «Сеть»: Band Lock, антенны, управление роутером">
<p align="center"><sub>«Сеть»: Band Lock, антенны, переподключение</sub></p>

</td>
</tr>
<tr>
<td width="50%" valign="top" align="center">

<img src="docs/images/android-connection.png" width="220" alt="Экран подключения Android">
<p align="center"><sub>Подключение: автопоиск и тестовый режим</sub></p>

</td>
<td width="50%" valign="top">

### 🧰 Сервис

- **Автопоиск роутера** по типовым адресам.
- **Тестовый режим** на обеих платформах: симулятор модема (вращение
  антенны, смена сот, CA, 5G, Band Lock, перезагрузка) — можно освоить
  программу без роутера.
- Экспорт сессии в **CSV для Excel** (Windows).
- **Диагностика** для отчёта об ошибке: сырые ответы API в JSON; IMEI,
  IMSI, ICCID, номер и серийный номер замаскированы, MAC-адреса (в том
  числе Wi-Fi), IP и DNS скрыты полностью. Номер соты и оператор остаются —
  без них диагностика бесполезна; по ним можно определить район вышки.
- Проверка режима **«белых списков»** оператора (РФ): TLS-рукопожатие с
  SNI, различает блокировку по IP и по имени сайта.
- Два языка: русский и английский.

</td>
</tr>
</table>

### Регистрация сети и сканер Beta

Основной экран и крышный режим показывают сигнал рабочей сети только при подтверждённом
нормальном обслуживании. Если модем принимает чужой сигнал без регистрации, вместо
рабочих метрик выводятся прочерки и предупреждение. Неизвестное состояние прошивки
показывается как «Регистрация в сети не подтверждена». Такие измерения не улучшают
рекорды и не включают звуковое наведение. Регистрация и мобильное интернет-соединение
показываются отдельно; установленное соединение ещё не гарантирует доступность сайтов.

**Сканер наблюдений · Beta:** Windows — вкладка «Вышка»; Android — меню.
Нажмите «Старт», медленно вращайте антенну с остановками, затем «Стоп».
Список содержит только наблюдения, которые действительно выдал модем. Сначала идут
зарегистрированные сети, далее — по медиане SINR, RSRQ, RSRP. Для каждого показателя
указаны медиана и диапазон последних 600 измерений; скорость интернета не оценивается.
Неизвестный Cell ID не заменяется PCI: такая запись не идентифицирует отдельную БС.
Максимум — 1000 записей за сбор. Windows сохраняет CSV, Android копирует отчёт.

«Поиск операторов» — отдельный запрос, который может временно прервать интернет.
Список операторов не является списком всех БС и не содержит их радиометрик.
Поддержка дополнительных сот зависит от модели и прошивки; неизвестные форматы не
интерпретируются. Сканер не переключает оператора и не меняет Band Lock.
При отключении от роутера сбор останавливается; новое подключение начинает новую сессию.

## 📱 Android

Коснитесь плитки RSRP, SINR, RSRQ или RSSI, чтобы видеть значение издалека. Рядом отображаются Band и Cell ID, когда модем передаёт эти данные. Для подключения к роутеру достаточно локальной сети, даже если мобильный интернет недоступен.

<table>
<tr>
<td align="center" width="25%"><img src="docs/images/android-monitor.png" alt="Монитор, тёмная тема"><br><sub>Монитор</sub></td>
<td align="center" width="25%"><img src="docs/images/android-monitor-sun.png" alt="Монитор, тема «Солнце»"><br><sub>Тема «Солнце»</sub></td>
<td align="center" width="25%"><img src="docs/images/android-info.png" alt="Информация о станции и лучшие соты"><br><sub>Вышка и лучшие соты</sub></td>
<td align="center" width="25%"><img src="docs/images/android-tools.png" alt="Band Lock и антенны"><br><sub>Band Lock и антенны</sub></td>
</tr>
</table>

<sub>Все скриншоты сняты в тестовом режиме: оператор, соты и номера —
вымышленные данные симулятора.</sub>

## 📥 Установка

### Windows

Скачайте `Hua4GMon-vX.Y.Z.exe` из [Releases] и запустите — установка не
нужна, это один файл (можно носить на флешке). Программа не сохраняет ни
настроек, ни паролей. При каждом запуске .exe распаковывается во временную
папку Windows (и удаляет её при выходе), а антивирус проверяет
распакованные файлы — поэтому время запуска зависит от компьютера и
антивируса. Всё это время видна заставка с ходом запуска: распаковка,
загрузка программы, построение окна.

<details>
<summary><b>SmartScreen, браузер или антивирус блокирует файл</b></summary>

<br>

При первом запуске неподписанного .exe Windows SmartScreen может
предупредить «Неизвестный издатель» — нажмите «Подробнее» →
«Выполнить в любом случае». Если файл не открывается, в PowerShell:
`Unblock-File .\Hua4GMon-vX.Y.Z.exe`.

Hua4GMon не подписан цифровой подписью, а упаковщиком PyInstaller
пользуются и авторы вредоносных программ, поэтому Chrome («Заблокировано
скачивание опасного файла»), SmartScreen или антивирус иногда принимают
новую сборку за опасную. Это ложное срабатывание: каждая сборка — новый
файл, и его репутация начинается с нуля. Скачивайте программу только со
страницы [Releases] и сверяйте SHA256 с указанным в релизе — в PowerShell:
`Get-FileHash .\Hua4GMon-vX.Y.Z.exe`. В Chrome заблокированный файл можно
сохранить из списка загрузок: стрелка «>» справа от файла.

</details>

Проверка программы без роутера (для обращения в поддержку):
`Hua4GMon-vX.Y.Z.exe --self-test отчёт.txt` — в файле отчёта версия и
результаты проверки библиотеки роутера и окна, в последней строке `OK`
или `FAIL`.

### Android

Скачайте `Hua4GMon-vX.Y.Z.apk` из [Releases] и установите (понадобится
разрешить установку из этого источника). Android 7.0–16.

> [!NOTE]
> **Обновление с 1.3.0 и старше:** начиная с 1.4.0 APK подписывается
> постоянным ключом. Старую версию нужно один раз удалить, дальше
> обновления ставятся поверх.

[Releases]: https://github.com/Sp0Xik/Hua4GMon/releases

## 📶 Поддерживаемые устройства

Hua4GMon работает поверх библиотеки
[huawei-lte-api](https://github.com/Salamek/huawei-lte-api) и обменивается данными с модемом в режиме HiLink. Доступные функции зависят от модели и прошивки. Среди моделей, перечисленных для библиотеки:

```
B310s-22, B311-221, B315s-22, B525s-23a, B525s-65a, B715s-23c, B528s,
B535-232, B628-265, B612-233, B818-263, E5180s-22, E5186s-22a,
E5576-320, E5577Cs-321, E8231, E5573s-320, SoyeaLink B535-333, E3131,
E8372h-608, E3372, E3531, E5530As-2, 5G CPE Pro 2 (H122-373),
5G CPE Pro (H112-372), 5G CPE6 (H165-383)
```

Предыдущие версии Hua4GMon проверялись на Huawei B636-336. Функции,
которые требуют подтверждения на реальном оборудовании (5G, коды
агрегации, переподключение связи и др.), перечислены в
[HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md) — результаты проверки на
вашей модели очень помогут проекту.

## 🛠️ Для разработчиков

```bash
git clone https://github.com/Sp0Xik/Hua4GMon
cd Hua4GMon
pip install -r requirements-dev.txt
python main.py --demo          # Windows-версия в тестовом режиме
pytest                         # тесты (UI-тесты — при наличии дисплея)
ruff check .
mypy                           # типы core/ и tools/ (настройки — в pyproject.toml)
```

UI-тесты в Linux запускаются под Xvfb: `xvfb-run -a pytest`. Тесты
Android-интерфейса требуют `pip install kivy==2.3.0`.

```mermaid
flowchart LR
    W["main.py<br/>Windows · Tkinter"] --> C
    A["android_main.py<br/>Android · Kivy"] --> C
    C["core/<br/>опрос · анализ · Band Lock · переводы"] --> L["huawei-lte-api"]
    L -->|HiLink API| R(("Роутер<br/>Huawei"))
```

| Платформа | Технологии | Точка входа |
| :-------- | :--------- | :---------- |
| Windows 10/11 | Tkinter + PyInstaller (один .exe) | `main.py` |
| Android 7–16 | Kivy + Buildozer | `android_main.py` |

Структура `core/`:

| Модуль | Назначение |
| :----- | :--------- |
| `router.py` | сессия с роутером и фоновый опрос — **единственный** модуль, импортирующий huawei-lte-api |
| `models.py` | типизированный снимок состояния модема (`Snapshot`) |
| `state.py` | пики, тренд, соты, лог сессии, устаревание данных |
| `band_lock.py` | безопасное планирование Band Lock (чтение → изменение → запись → проверка) |
| `rf.py`, `signal_analysis.py` | RF-аналитика и оценка качества |
| `parsers.py`, `constants.py` | разбор ответов роутера, таблица LTE-бэндов 3GPP |
| `errors.py` | классификация ошибок и понятные сообщения |
| `demo.py` | симулятор модема для тестового режима |
| `discovery.py`, `whitelist.py`, `export.py`, `i18n.py` | автопоиск, белые списки, CSV/диагностика, переводы |

<details>
<summary><b>Сборка</b></summary>

<br>

CI (`.github/workflows/`) проверяет код на Python 3.11–3.14,
гоняет тесты и на Windows, и собирает обе платформы; на теге `vX.Y.Z`
выпускает релиз. Windows: `pip install -r requirements-build.txt`, затем
`pyinstaller --noconfirm packaging/windows.spec` — получится один
`dist/Hua4GMon.exe` (VERSIONINFO берётся из `core/__init__.py`,
неиспользуемые файлы отсекает `tools/bundle_filter.py`, заставка —
`packaging/splash.png`). CI запускает собранный .exe с `--self-test`.
Загрузчик PyInstaller в CI собирается из исходников
(`PYINSTALLER_COMPILE_BOOTLOADER`), а `tools/bootloader_check.py` проверяет,
что он не совпадает с готовым из PyPI: так браузеры и антивирусы реже
принимают .exe за опасный. Надёжно убирает такие срабатывания только
подпись кода (например, бесплатная для open source программа SignPath
Foundation); о ложном срабатывании можно сообщить
[Google](https://safebrowsing.google.com/safebrowsing/report_error/) и
[Microsoft](https://www.microsoft.com/en-us/wdsi/filesubmission).

Android: стек Buildozer 1.5.0 + python-for-android
v2024.01.21 + NDK 25b закреплён для релиза. Еженедельная задача «canary» проверяет Buildozer
1.6.0 с p4a v2026.05.09 и NDK 28c и на релиз не влияет. Все Linux-задачи CI закреплены на раннере
`ubuntu-24.04`: `ubuntu-latest` переходит на 26.04, а для неё Buildozer
требует другой стек (p4a develop, API 36, NDK 29). Известное ограничение
стека: NDK 25b
собирает библиотеки для страниц памяти 4 КБ, поэтому на устройствах со
страницами 16 КБ (часть Android 15+) APK может не запуститься.

</details>

<details>
<summary><b>Релиз</b></summary>

<br>

Тег `vX.Y.Z` (равный `__version__`) создаёт **черновик** релиза:
к нему прикрепляют .exe и APK два разных workflow. Опубликуйте черновик
вручную (Releases → Edit → Publish), когда в нём есть оба файла, их SHA256
и лицензии, и поставьте в CHANGELOG дату релиза. Уведомления о лицензиях
(`THIRD-PARTY-NOTICES.txt`) CI собирает сам при каждой сборке из
установленных версий — после обновления зависимостей ничего делать не нужно.

</details>

<details>
<summary><b>Подпись APK</b></summary>

<br>

Релизный APK подписывается ключом из секретов
репозитория (Settings → Secrets and variables → Actions):
`ANDROID_KEYSTORE_BASE64` (keystore в base64), `ANDROID_KEYSTORE_PASSWORD`,
`ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`. Без них в обычных сборках
получается debug-APK, а сборка по тегу останавливается.

</details>

## 🙏 Благодарности

**Владимир Левкин — главный тестировщик и идейный вдохновитель Hua4GMon.** Спасибо Владимиру за полевые испытания и видео, в которых видно, как монтажник пользуется программой при настройке антенны. [YouTube-канал Владимира Левкина](https://www.youtube.com/@VladimirLevkin_KoPSS_Tyumen)

Отдельный **респект [Adam Schubert (Salamek)][salamek]** и контрибьюторам
библиотеки [huawei-lte-api][hla-repo] — без их работы по разбору веб-API
роутеров Huawei этот проект был бы невозможен.

[salamek]: https://github.com/Salamek
[hla-repo]: https://github.com/Salamek/huawei-lte-api

## 📄 Лицензия

Код Hua4GMon — MIT, см. [LICENSE](LICENSE). Сборки включают сторонние
компоненты под их собственными лицензиями (huawei-lte-api — LGPL-3.0,
шрифт DejaVu и др.); список и тексты — в [LICENSE](LICENSE) и папке
[LICENSES](LICENSES/).

## 🤝 Вклад

Issue и pull request приветствуются — порядок работы описан в
[CONTRIBUTING.md](CONTRIBUTING.md). Особенно ценны результаты проверки на
разных моделях Huawei (см. [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md),
для них есть отдельный шаблон issue) и диагностика из программы при
ошибках — шаблон issue подскажет, что приложить. Об уязвимостях —
не в открытом issue, а как описано в [SECURITY.md](SECURITY.md).
