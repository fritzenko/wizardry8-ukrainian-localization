<p align="center">
  <img src="docs/images/wiz8_uk_banner.jpg" alt="Wizardry 8 — Українська локалізація" width="100%">
</p>

# Wizardry 8 — Українська локалізація (100%)

[![Release](https://img.shields.io/github/v/release/fritzenko/wizardry8-ukrainian-localization?label=Реліз&color=d4af55)](https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/latest)
[![Coverage](https://img.shields.io/badge/Переклад-100%25%20(16%20781%20запис)-2e8b57)](#особливості-локалізації)
[![Platform](https://img.shields.io/badge/Платформи-Steam%20%7C%20GOG%20%7C%20Steam%20Deck-1f6feb)](#встановлення)
[![License](https://img.shields.io/badge/Ліцензія-MIT-blue)](LICENSE)

Повна неофіційна українська локалізація (українізатор) для класичної RPG **Wizardry 8** (Steam / GOG v1.2.4): 100% усіх текстів гри (~132 000 слів), 30 нативних растрових шрифтів `.STI`, 6 графічних UI-панелей, двомовна система ключових слів у діалогах усіх 165 НІП та зручний самодостатній інсталятор для Windows.

Локалізація встановлюється максимально чисто як окремий патч-архів `Patches\PATCH.002` + точковий патч таблиці кодування у `Wiz8.exe` — оригінальні `Data\DATA.SLF` і `Patches\PATCH.001` не змінюються, а всі попередні збереження повністю сумісні.

---

## Завантаження (v1.0.0)

| Файл | Розмір | Призначення |
|---|---|---|
| [**Wizardry8_UK_Installer_v1.0.exe**](https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/download/v1.0.0/Wizardry8_UK_Installer_v1.0.exe) | 1.51 МБ | Самодостатній інсталятор для Windows (автопошук гри, 1 клік, резервна копія) |
| [**Wizardry8_UK_Installer_v1.0.zip**](https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/download/v1.0.0/Wizardry8_UK_Installer_v1.0.zip) | 1.49 МБ | Архів з інсталятором та інструкцією `README_UK.txt` |
| [**SHA256.txt**](https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/download/v1.0.0/SHA256.txt) | 275 Б | Контрольні суми SHA-256 для перевірки файлів |

> **Усі релізи:** [github.com/fritzenko/wizardry8-ukrainian-localization/releases](https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/latest)

---

## Особливості локалізації

* **100% переклад усіх текстів гри (`16 781` запис, ~132 000 слів):**
  * **Інтерфейс і бойовий журнал (`STRINGDATA.DAT`):** 2 405 рядків, адаптованих під ширину всіх повзунків, кнопок, таблиць і вікон налаштувань.
  * **Усі 9 ігрових баз даних (`.DBS`):** 818 предметів і 326 детальних описів, 144 закляття та 101 опис, 595 монстрів (усі 4 відмінкові/числові форми), 60 локацій, 264 факти журналу, 36 снарядів і 139 записів НІП/супутників.
  * **Усі 36 характерів персонажів загону (`QUOTES\PCS\*.MSG`):** 2 895 реплік із дотриманням граматичного роду (чоловічого та жіночого) для кожного голосу.
  * **Повідомлення локацій (`MESSAGES\*.MSG`):** 239 текстових подій на 15 мапах Домінуса.
  * **Усі 165 скриптів НІП (`NPC SCRIPTS\*.NSF`):** ~7 000 сторінок діалогів, збережено всі службові сентенели рушія (`UNKNOWN`, `BLANK`, `CLASSIFIED`, `SOUND`, `EMPTY`) та верифіковано кожну сторінку реальним `MSVCRT!sprintf("%S")` / `swprintf(L"%S")`.
  * **Титри (`CREDITS.TXT`) та 43 системні рядки `Wiz8.exe`:** включаючи панель ключових тем діалогу.
* **Двомовні ключові слова НІП:** усі клікабельні теми відображаються українською, але під час ручного введення ключового слова працюють як **українські**, так і **оригінальні англійські** варіанти.
* **30 нативних українських растрових шрифтів (`.STI`):**
  * Додано повний український алфавіт і типографіку (`81` гліф: `А–Я, а–я, Є, є, І, і, Ї, ї, Ґ, ґ, « » – — … № ’`) через CP1251-розширену таблицю `CreateFontTranslationTable` (слоти `154..234`), не зачіпаючи ASCII (`0..92`) та службові іконки (`149..153`).
  * Дрібні UI-шрифти (`WIZ_TEXT_FONT*`, `FONT10ARIAL*`, `FONT12POINT1`, `BUTTONFONT`, `CALLIGRAPHYFONT*`, `WIZFONT*`) згенеровано в рідному 1-бітному піксельно-хінтованому режимі з точним вирівнюванням базової лінії (`0` піксельних відхилень).
  * Для `SMFNT.STI` та `TINYMONOFONT.STI` (скорочення класів персонажів `ВОЇ`, `МАГ`, `САМ`, `МОН` тощо) вручну створено симетричний 5×5 піксель-арт у стилі Sir-Tech.
  * Усі `.STI` проходять сувору перевірку Sir-Tech ETRLE-компресії (100% сумісність із 16-бітним блітером `Wiz8.exe`).
* **6 локалізованих графічних UI-панелей (`.STI`):** головне меню (*Вступ / Нова гра / Завантажити / Титри / Налаштування / Вихід* у всіх 4 станах), кнопки налаштувань та кнопки збереження/завантаження.
* **Єдиний глосарій:** усі раси, професії, школи магії, фракції, локації та імена НІП узгоджено в [glossary.md](glossary.md).

---

## Прев'ю

<details>
<summary><b>Усі 30 українських шрифтів (.STI)</b></summary>
<p align="center">
  <img src="docs/images/ukrainian_fonts_preview.png" alt="Прев'ю 30 українських шрифтів Wizardry 8" width="100%">
</p>
</details>

<details>
<summary><b>Локалізована графіка меню та кнопок (.STI)</b></summary>
<p align="center">
  <img src="docs/images/ui_buttons_preview.png" alt="Прев'ю локалізованих кнопок меню та налаштувань" width="100%">
</p>
</details>

<details>
<summary><b>Налаштування: порівняння оригіналу та української локалізації</b></summary>
<p align="center">
  <img src="docs/images/settings_qa_preview.png" alt="Порівняння екрана налаштувань Wizardry 8 EN vs UK" width="100%">
</p>
</details>

---

## Встановлення

### Windows (Steam / GOG v1.2.4)

1. Закрийте **Wizardry 8**, якщо гра запущена.
2. Завантажте й запустіть [**Wizardry8_UK_Installer_v1.0.exe**](https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/latest) *(якщо Windows SmartScreen покаже попередження для непідписаного файлу — натисніть «Докладніше» → «Виконати все одно»; повний вихідний код відкритий у [`installer/Wiz8UkInstaller.cs`](installer/Wiz8UkInstaller.cs))*.
3. Інсталятор автоматично знайде теку гри (за потреби вкажіть її вручну кнопкою **«Огляд...»**).
4. Натисніть **«Встановити українізатор»** (1–2 секунди; оригінал `Wiz8.exe` автоматично зберігається у `_ukrainizer_backup`).
5. Запустіть гру — українська мова активується одразу!

### Видалення / відновлення оригіналу

Запустіть `Wizardry8_UK_Installer_v1.0.exe` та натисніть **«Відновити оригінал»**. Файл `Wiz8.exe` буде побайтово відновлено з `_ukrainizer_backup`, `Patches\PATCH.002` — видалено.

### Тихий режим (LBK Launcher / скрипти / Steam Deck)

```powershell
# Встановлення
Wizardry8_UK_Installer_v1.0.exe --install "C:\Шлях\до\Wizardry8" --silent

# Сумісний формат (NSIS/Inno)
Wizardry8_UK_Installer_v1.0.exe /S /D="C:\Шлях\до\Wizardry8"

# Відновлення оригіналу
Wizardry8_UK_Installer_v1.0.exe --restore "C:\Шлях\до\Wizardry8" --silent

# Перевірка стану встановлення
Wizardry8_UK_Installer_v1.0.exe --status "C:\Шлях\до\Wizardry8"
```

---

## Контрольні суми (SHA-256)

```text
Wizardry8_UK_Installer_v1.0.exe (1 584 640 байт): CAFB5971A4CECC97E42B5FC2D0616DC844D734B0A7EF07F03BD776F24E241D67
Wizardry8_UK_Installer_v1.0.zip (1 565 825 байт): DB810BCC8B270E8FA51A8F6588E9EA40659D2103E6FC2AC87FD5A770F787D622
```

---

## Часті запитання (FAQ)

* **Чи сумісна локалізація зі старими збереженнями?**
  Так. Усі наявні сейви завантажуються й працюють без жодних проблем.
* **Чи змінюються оригінальні архіви `Data\DATA.SLF` або `Patches\PATCH.001`?**
  Ні. Усі перекладені ресурси й шрифти ізольовано в окремому патч-архіві `Patches\PATCH.002`, який перекриває оригінали стандартним механізмом рушія Sir-Tech.
* **Чи працює введення ключових слів у діалогах із НІП?**
  Так. Можна клікати українські теми у списку праворуч або вводити слова з клавіатури як українською, так і англійською.
* **Знайшли помилку, одрук або накладання тексту?**
  Створіть [Issue](https://github.com/fritzenko/wizardry8-ukrainian-localization/issues) (бажано зі скріншотом або точною фразою) або надішліть Pull Request із правкою у `translations/*.json`.

---

## Структура репозиторію та збірка з вихідного коду

Репозиторій містить **лише** власні інструменти, код інсталятора та українські рядки перекладу (без жодних оригінальних ресурсів, шрифтів, бінарників чи англійських текстів гри):

```text
├── glossary.md                    # Канонічний глосарій термінів, рас, класів і локацій
├── installer/
│   ├── Wiz8UkInstaller.cs         # Повний код Windows-інсталятора (C# / .NET Framework 4.x)
│   └── wiz8_uk.ico                # Іконка інсталятора
├── tools/
│   ├── encoding.py                # Кодек CP1251-widened UTF-16 та обфускації 0x9696
│   ├── slf.py                     # Читач VFS та сортований під bsearch пакувальник .SLF
│   ├── formats.py                 # Парсери/пакувальники STRINGDATA, 9 .DBS, 51 .MSG, 165 .NSF
│   ├── exe_patch.py               # Ідемпотентний патчер Wiz8.exe (TranslationTable + 43 рядки)
│   ├── sti_font.py                # Кодек STCI ETRLE .STI та генератор 30 українських шрифтів
│   ├── ui_gfx.py                  # Локалізатор 6 графічних UI-файлів .STI
│   ├── extract_all.py             # Екстрактор текстів із DATA.SLF + PATCH.001
│   ├── build_patch.py             # Збірка Patches\PATCH.002 та патч Wiz8.exe
│   ├── verify_all.py              # 8-рівневий автоверифікатор (ETRLE, MSVCRT sprintf, гліфи)
│   ├── build_installer_payload.py # Пакування компактного delta-payload та іконки
│   └── build_installer.ps1        # Повна збірка EXE + ZIP + SHA256.txt
├── translations/                  # Українські JSON-каталоги перекладу (16 781 запис) та титри
└── docs/                          # Посібник Steam (BBCode), картка LBK Launcher, прев'ю
```

Щоб зібрати інсталятор самостійно (потрібна ліцензійна копія Wizardry 8 v1.2.4, Python 3.10+ із `Pillow` та `numpy`, Windows із вбудованим .NET Framework `csc.exe`):

1. Скопіюйте вміст репозиторію в теку `<Wizardry8>\uk_loc\`.
2. Запустіть із кореня гри:
   ```powershell
   powershell -ExecutionPolicy Bypass -File uk_loc\tools\build_installer.ps1
   ```

---

## Ліцензія та відмова від відповідальності

Код інструментів та інсталятора поширюється під ліцензією **MIT** ([LICENSE](LICENSE)).
Це неофіційна фанатська локалізація, яка не пов'язана з Sir-Tech чи Drecom і не поширює жодних захищених авторським правом файлів гри.
