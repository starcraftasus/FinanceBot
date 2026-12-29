# Security policy

## Reporting

Use GitHub's private vulnerability reporting for this repository once it is published. For a private installation, contact its maintainer through an existing private channel. Include the version, affected component, and steps using synthetic data. Keep credentials, account numbers, Telegram IDs and financial records out of reports and issue threads.

## Banking data and document workflows / Банковские данные и документооборот

Connect official bank APIs only with permission from account holders. The server operator controls API keys and private configuration. Issued access should be scoped to accounts and information needed for bookkeeping and financial monitoring. Telegram receives the data and documents sent in chats. Optional OpenAI glossary help receives a fixed prompt about financial terms.

Подключайте официальные банковские API только с разрешения владельцев счетов. Учётными данными и конфигурацией распоряжается администратор развёртывания. Выдавайте права чтения на сведения и счета, необходимые для бухгалтерского учёта и финансового мониторинга. Данные и документы из сообщений проходят через Telegram. Опциональная справка OpenAI получает фиксированный запрос о финансовых терминах.

## Deployment

- Use one FinanceBot worker per dedicated bot token. Keep the bot in private chats and grant each Telegram user access per organization. The first run starts with an empty access list.
- Keep config, tokens, certificates and keys in an owner-readable private directory. Use bank credentials scoped to read access. Rotate secrets outside Git and mount the directory read-only in Docker.
- Telegram is a third-party transport. Authorized users and Telegram receive the data sent to the chat. The bot requests protected messages and sends report files only when an exporter asks for them. Treat downloaded reports as sensitive.
- Demo has a separate synthetic data source. Compose disables network access for the offline demo. The Telegram demo can send synthetic results to Telegram. Demo documents can be saved. Real bank documents are sent with Telegram content protection enabled. Demo workspace edits are isolated per user, held in memory, and limited to preset names and synthetic accounts. If explicitly enabled, Help can also query OpenAI.
- Bank and Telegram payloads are processed in memory. Do not enable verbose HTTP logging on this deployment. The application logs generic errors without credentials and bank responses.
- Keep the host and Python dependencies updated. Run under a dedicated unprivileged user, keep credentials outside the build context, and protect configuration backups with restricted access.
- Updates can reuse recent screens in the same process, subject to current grants. After changing access, restart the worker and have users reopen the bank menus.
