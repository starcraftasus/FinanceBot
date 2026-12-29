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
python -m financebot demo-export --organization demo2 --period month --format pdf --output demo.pdf
python -m financebot demo-export --organization demo4 --period week --format csv --output demo.csv
python -m unittest discover -s tests -v
```

Add `--date YYYY-MM-DD` to reproduce a demo period. The export path must be new. Files are created with owner-only permissions on Linux.

Добавьте `--date YYYY-MM-DD` для воспроизводимого периода. Файл создаётся по новому пути с правами только для владельца в Linux.

## Telegram

Create your own bot via BotFather. The app uses long polling and one worker. Starting the worker clears that bot's Telegram webhook and drops queued updates. Use a bot token dedicated to this deployment. Create `private/` with mode `0700` and files with mode `0600`. Store the bot token alone in `private/telegram.token`. Keep settings and credentials out of Git.

Создайте отдельного бота через BotFather. Приложение использует длинный опрос в одном процессе. При старте снимает webhook и очищает очередь обновлений **своего** бота. Создайте `private/` с правами `0700` и файлы с правами `0600`. В `private/telegram.token` поместите только токен. Настройки и ключи храните вне Git.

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

A `viewer` sees balances and recent activity. An `exporter` can additionally download reports. Each grant applies to one organization. Configure only the grants each user needs. Changes to settings require restarting this FinanceBot worker. Old account buttons should be reopened after restart.

`viewer` видит остатки и операции. `exporter` дополнительно скачивает выписки. Каждое разрешение действует для одной организации. После правок перезапустите этот экземпляр FinanceBot и откройте меню счетов заново.

For Docker, set `FINANCEBOT_UID` and `FINANCEBOT_GID` in a local `.env` from `id -u` and `id -g` so the non-root bot can read the mounted private files. Start the bot and send `/start` in a private chat. Local Python uses the second command instead.

Для Docker установите `FINANCEBOT_UID` и `FINANCEBOT_GID` в локальном `.env` по выводу `id -u` и `id -g`. Запустите бота и отправьте `/start` в личном чате. Для Python используйте вторую команду.

```sh
docker compose --profile telegram up --build bot
```

```sh
FINANCEBOT_CONFIG=private/settings.json TELEGRAM_TOKEN_FILE=private/telegram.token python -m financebot bot
```

## Optional OpenAI help / Справка OpenAI

Set `OPENAI_API_KEY_FILE` to a protected file containing an API key and `OPENAI_MODEL` to an available model in your OpenAI project. Use container paths such as `/run/financebot/openai.token` with Compose. The Help button uses a fixed educational prompt and sets `store: false`. User text, identities, organizations and financial data stay out of the OpenAI request. The offline CLI always uses local help.

Укажите файл ключа в `OPENAI_API_KEY_FILE` и доступную модель своего проекта в `OPENAI_MODEL`. Для Compose используйте путь внутри контейнера. Кнопка справки отправляет фиксированный учебный запрос с `store: false`. Тексты пользователя, идентификаторы, сведения об организациях и финансовые данные в запрос не попадают. Автономное демо всегда использует локальную справку.

[Telegram Bot API](https://core.telegram.org/bots/api) · [OpenAI Responses API](https://platform.openai.com/docs/api-reference/responses)
