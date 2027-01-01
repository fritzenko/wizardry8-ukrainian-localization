# Дані для подання локалізації в LBK Launcher / KULI

Нижче зібрано всю технічну інформацію для додавання українізатора **Wizardry 8** до **LBK Launcher** / каталогу **KULI**.

## Картка локалізації

* **Назва гри:** Wizardry 8
* **Steam AppID:** `245450`
* **Підтримувані платформи:** Steam, GOG (v1.2.4; також працює під Wine/Proton на Steam Deck)
* **Версія локалізації:** `1.1.0`
* **Покриття:** 100% усіх текстів гри (16 781 запис, ~132 000 слів: інтерфейс, 9 баз `.DBS`, 51 `.MSG` із 36 голосами персонажів, 165 НІП `.NSF`, титри), 30 нативних українських шрифтів `.STI`, 6 графічних UI-панелей `.STI`, двомовні ключові слова НІП.
* **Тип дистрибутива:** Самодостатній патчер-інсталятор `Wizardry8_UK_Installer_v1.1.exe` (~1.71 МБ, .NET Framework 4.x, 0 зовнішніх залежностей).

## Команди тихого встановлення / видалення для інтеграції в LBK Launcher

Інсталятор підтримує повний консольний/тихий режим без вікон із коректними кодами повернення (`0` — успіх, `1` — помилка):

```text
Встановлення (стандартне):
  Wizardry8_UK_Installer_v1.1.exe --install "{GAME_DIR}" --silent

Встановлення (NSIS/Inno-сумісний формат):
  Wizardry8_UK_Installer_v1.1.exe /S /D="{GAME_DIR}"

Видалення (повне побайтове відновлення Wiz8.exe та видалення PATCH.002):
  Wizardry8_UK_Installer_v1.1.exe --restore "{GAME_DIR}" --silent

Перевірка стану:
  Wizardry8_UK_Installer_v1.1.exe --status "{GAME_DIR}"
```

## Які файли змінюються у теці гри

* `Wiz8.exe` — точковий патч (57 блоків, 2 703 байти: таблиця символів CP1251 у `CreateFontTranslationTable`, 43 захардкоджені системні рядки та українська клавіатура в діалогах)
* `Patches\PATCH.002` — автономний архів Sir-Tech `.SLF` (6.18 МБ, 263 файли); оригінальні `Data\DATA.SLF` і `Patches\PATCH.001` не змінюються
* Резервна копія `Wiz8.exe` створюється автоматично в `{GAME_DIR}\_ukrainizer_backup\Wiz8.exe` (~2.7 МБ; повністю видаляється після `--restore`)

## Посилання (GitHub Releases)

* **Репозиторій (відкритий код):** https://github.com/fritzenko/wizardry8-ukrainian-localization
* **Сторінка релізу v1.1.0:** https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/tag/v1.1.0
* **Пряме посилання на `.exe`:** https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/download/v1.1.0/Wizardry8_UK_Installer_v1.1.exe
* **Пряме посилання на `.zip`:** https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/download/v1.1.0/Wizardry8_UK_Installer_v1.1.zip
* **SHA-256 (`SHA256.txt`):** https://github.com/fritzenko/wizardry8-ukrainian-localization/releases/download/v1.1.0/SHA256.txt
  * `Wizardry8_UK_Installer_v1.1.exe`: `054C1FE4E4403937A541BE1597D6617848CD73EA91FB40FBE86CFA5B472CE76B`
  * `Wizardry8_UK_Installer_v1.1.zip`: `9E9F74FC9E0727126C7F417D2AB2CED40B8653485E1BE4F072C889061DBB597A`
