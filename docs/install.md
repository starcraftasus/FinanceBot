# Installation and demo / Установка и демо

## Offline Docker demo / Демо через Docker

Use Docker Engine with Docker Compose v2. Building the image downloads a Python base, Debian system packages and hashed Python packages. The demo container uses `network_mode: none`.

Для сборки нужны Docker Engine, Docker Compose v2 и доступ к репозиториям зависимостей. Демо-контейнер запускается с `network_mode: none`.

```sh
docker compose build demo
docker compose run --rm demo
docker compose run --rm demo demo --date 2026-12-30
```

## Local Python demo / Локальное демо через Python

Use Python 3.12, Cairo, tzdata and DejaVu Sans. Debian and Ubuntu package names are shown below. On other distributions install their equivalents.

Для Linux нужны Python 3.12, Cairo, данные часовых поясов и DejaVu Sans. Для Debian и Ubuntu:

```sh
sudo apt-get install python3-venv libcairo2 fonts-dejavu-core tzdata
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python -m pip check
python -m financebot demo
python -m financebot demo-export --organization demo2 --bank tbank --period week --format pdf --output demo.pdf
python -m financebot demo-export --organization all --period history --format csv --output demo.csv
python -m financebot demo-export --organization all --period history --format xlsx --output demo.xlsx
python -m financebot demo-export --organization demo1 --period month --format 1c --output demo-1c.txt
```

Add `--date YYYY-MM-DD` to reproduce a demo period. `--period history` selects 90 days. Set both `--start` and `--end` in ISO format for a custom range within the last 180 days. Use `--account rub` or `--account fx` together with one organization and bank to choose a single account. `--organization all` exports all demo organizations. The export path must be new. Files are created with owner-only permissions on Linux.

Добавьте `--date ГГГГ-ММ-ДД` для воспроизводимого периода. `--period history` выбирает 90 дней. Для произвольного периода в пределах последних 180 дней передайте `--start` и `--end` в формате ISO. Для отдельного счёта укажите организацию, банк и `--account rub` или `--account fx`. `--organization all` выгружает все демо-организации. Файл создаётся по новому пути с правами только для владельца в Linux.

PDF shows a demo banner on each page. CSV uses UTF-8 with BOM and semicolons. XLSX has separate summary and transactions sheets. 1C TXT uses Windows-1251 and 1CClientBankExchange 1.03, with RUB account sections and fictional, non-routable bank details. Actual import depends on the 1C configuration and was not tested. PDFs over 4,000 operations can be exported as CSV or XLSX, or split into shorter periods.

PDF помечен на каждой странице. CSV использует UTF-8 с BOM и разделитель «точка с запятой». В XLSX остатки и операции находятся на разных листах. TXT для 1С использует Windows-1251 и формат 1CClientBankExchange 1.03 с рублёвыми счетами и вымышленными реквизитами, непригодными для расчётов. Импорт в установленную 1С не проверялся. Если в PDF больше 4 000 операций, выберите CSV или XLSX либо сократите период.

[Стандарт файлового обмена 1С](https://v8.1c.ru/tekhnologii-obmena-dannymi-i-integratsiya/standarty-i-formaty/standart-obmena-s-sistemami-klient-banka/)

## Development checks / Проверки для разработки

See [CONTRIBUTING.md](../CONTRIBUTING.md) for installing the locked development dependencies and running lint, type, security and coverage checks locally.

Установка зафиксированных зависимостей разработки и команды Ruff, mypy, Bandit, pytest и Gitleaks приведены в [CONTRIBUTING.md](../CONTRIBUTING.md).

## Telegram

Create your own bot via BotFather. The app uses long polling and one worker. Starting the worker clears that bot's Telegram webhook and drops queued updates. Use a bot token dedicated to this deployment. Create `private/` with mode `0700` and files with mode `0600`. Store the bot token alone in `private/telegram.token`. Keep settings and credentials out of Git.

Создайте отдельного бота через BotFather. Приложение использует длинный опрос в одном процессе. При старте снимает webhook и очищает очередь обновлений **своего** бота. Создайте `private/` с правами `0700` и файлы с правами `0600`. В `private/telegram.token` поместите только токен. Настройки и ключи храните вне Git.

### First Telegram user / Первый пользователь Telegram

Before starting FinanceBot, open a private chat with your new bot and send a unique identification phrase of your choice. Configure this dedicated bot without a webhook for this step. With the local Python dependencies installed, run the snippet from the project directory and enter the same phrase. It prints only the matching numeric user ID. Copy that ID into your private settings file. If there are multiple matches, send a new phrase and repeat.

Перед первым запуском откройте личный чат со своим новым ботом и отправьте уникальную контрольную фразу. На этом шаге у выделенного бота не должно быть webhook. Установите локальные зависимости Python, выполните фрагмент из каталога проекта и введите ту же фразу. Команда выведет только числовой ID совпавшего отправителя. Если совпадений несколько, отправьте новую фразу и повторите.

```sh
python - <<'PYID'
from pathlib import Path

import requests

token = Path("private/telegram.token").read_text(encoding="utf-8").strip()
phrase = input("Identification phrase / Контрольная фраза: ").strip()
if not phrase:
    raise SystemExit("Enter a nonempty phrase.")
try:
    response = requests.post(
        f"https://api.telegram.org/bot{token}/getUpdates",
        json={"allowed_updates": ["message"], "limit": 100},
        timeout=15,
        allow_redirects=False,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise ValueError()
except (requests.RequestException, ValueError):
    raise SystemExit("Telegram request failed. Check the dedicated bot, webhook and token file.") from None
matches = set()
for update in payload["result"]:
    message = update.get("message", {})
    sender = message.get("from", {}).get("id")
    chat = message.get("chat", {})
    if chat.get("type") == "private" and chat.get("id") == sender and sender and message.get("text") == phrase:
        matches.add(sender)
if len(matches) != 1:
    raise SystemExit("Send a new identification phrase to your bot and try again.")
print(matches.pop())
PYID
```

[Telegram getUpdates](https://core.telegram.org/bots/api#getupdates) · [BotFather](https://t.me/botfather/)

Put this JSON in `private/settings.json`. Replace the placeholder key with your numeric Telegram user ID, kept as a JSON string. Configure the IDs from a trusted source you control. The placeholder is deliberately invalid and startup will reject it.

Запишите JSON в `private/settings.json`. Вместо заполнителя укажите свой числовой Telegram ID как строковый ключ JSON. Проверяйте ID по доверенному источнику. Заполнитель специально сделан непригодным для запуска.

```json
{
  "timezone": "Europe/Moscow",
  "access": {
    "YOUR_TELEGRAM_USER_ID": {
      "demo1": "exporter",
      "demo2": "viewer",
      "demo3": "viewer",
      "demo4": "exporter"
    }
  }
}
```

The deployment administrator is the server operator who edits the configuration. To enable the first user, enter their Telegram ID in the settings block with an `exporter` grant for an appropriate organization. Telegram has no separate administrator role. A `viewer` sees balances and recent activity. An `exporter` can additionally download reports. Each grant applies to one organization. Configure only the grants each user needs. Changes to settings require restarting this FinanceBot worker. Reopen account menus after restart. Demo edits are private, in memory, and reset on restart. A demo exporter can add personal organizations. Reset restores only the demo organizations allowed by their configured grants.

Администратор развёртывания управляет конфигурацией на сервере. Для первого пользователя укажите его Telegram ID и роль `exporter` в нужной организации. Отдельной роли администратора в боте нет. `viewer` видит остатки и операции. `exporter` дополнительно скачивает выписки. Каждое разрешение действует для одной организации. После правок конфигурации перезапустите этот экземпляр FinanceBot и откройте меню счетов заново. Изменения демо хранятся в памяти отдельно для каждого пользователя и сбрасываются при перезапуске. Пользователь с правом выгрузки может добавить личные демо-организации. Сброс восстанавливает только исходные организации, разрешённые его настройками.

For Docker, set `FINANCEBOT_UID` and `FINANCEBOT_GID` in a local `.env` from `id -u` and `id -g` so the non-root bot can read the mounted private files. Start the bot and send `/start` in a private chat. Local Python uses the second command instead.

Для Docker установите `FINANCEBOT_UID` и `FINANCEBOT_GID` в локальном `.env` по выводу `id -u` и `id -g`. Запустите бота и отправьте `/start` в личном чате. Для Python используйте вторую команду.

```sh
docker compose --profile telegram up --build bot
```

```sh
FINANCEBOT_CONFIG=private/settings.json TELEGRAM_TOKEN_FILE=private/telegram.token python -m financebot bot
```

## Optional OpenAI help / Справка OpenAI

Set `OPENAI_API_KEY_FILE` to a protected file containing an API key and `OPENAI_MODEL` to an available model in your OpenAI project. Use container paths such as `/run/financebot/openai.token` with Compose. The optional OpenAI help button uses a fixed educational prompt and sets `store: false`. User text, identities, organizations and financial data stay out of the OpenAI request. The offline CLI always uses local help.

Укажите файл ключа в `OPENAI_API_KEY_FILE` и доступную модель своего проекта в `OPENAI_MODEL`. Для Compose используйте путь внутри контейнера. Кнопка справки отправляет фиксированный учебный запрос с `store: false`. Тексты пользователя, идентификаторы, сведения об организациях и финансовые данные в запрос не попадают. Автономное демо всегда использует локальную справку.

[Telegram Bot API](https://core.telegram.org/bots/api) · [OpenAI Responses API](https://platform.openai.com/docs/api-reference/responses)


## Updates and backups / Обновление и резервное копирование

Before changing versions, keep a protected backup of `private/` and local deployment settings, including a Compose `.env` if used. Record the current version or Git commit. Verify permissions, install the new locked dependencies or rebuild the image from the reviewed checkout, and run the offline demo and tests. Restart only your FinanceBot instance. Check `/start`, your organization grants, and one expected read operation with an authorized account. If the check fails, roll back to the recorded revision and compatible private configuration.

Перед обновлением сделайте защищённую резервную копию `private/` и локальных настроек развёртывания, в том числе `.env` для Compose, если он используется. Запишите текущую версию или коммит. Проверьте права на файлы, установите зависимости с хешами либо пересоберите образ из проверенного состояния, затем запустите демо и тесты. Перезапустите свой экземпляр FinanceBot и проверьте `/start`, права по организациям и один разрешённый запрос чтения. При сбое вернитесь к записанной версии и совместимой конфигурации.

## Troubleshooting / Решение распространённых проблем

| Symptom / Симптом | Check / Что проверить |
| --- | --- |
| Access denied / Доступ закрыт | Numeric Telegram ID in `access`, a grant for the requested organization, and a private chat. Restart after config changes / Числовой ID в `access`, право на нужную организацию и личный чат. После правок перезапустите экземпляр |
| Empty or unavailable bank data / Банк не вернул данные | Mode, bank endpoint, authorized accounts, valid read token, and the CA and client certificate when required / Режим, контур банка, разрешённые счета, токен чтения, доверенный CA и клиентский сертификат |
| Worker cannot read files / Бот не читает файлы | Check bind mount, container UID/GID and file permissions / Проверьте подключение каталога, UID/GID контейнера и права файлов |
| No reply in Telegram / Бот не отвечает | Check that a single worker uses the dedicated token and can reach Telegram Bot API / Проверьте, что выделенный токен использует один процесс и у него есть доступ к Telegram Bot API |
| Export interrupted / Выгрузка прервалась | Try a shorter period and reopen the account menu after restarting the bot / Выберите меньший период и откройте меню счетов заново после перезапуска |

[Docker Compose documentation](https://docs.docker.com/compose/gettingstarted/) · [Bank integrations](banks.md)
