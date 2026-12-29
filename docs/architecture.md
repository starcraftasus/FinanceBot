# Architecture and extension / Архитектура и расширение

| Component | Responsibility / Назначение |
| --- | --- |
| [Telegram transport](../financebot/telegram.py) | Long polling by one worker, private-chat validation, sending messages and files / Длинный опрос одним процессом, проверка личного чата, отправка сообщений и файлов |
| [Configuration](../financebot/settings.py) and [bank menus](../financebot/bot.py) | Load organizations, bank connections, and user grants, then check permissions on each interaction / Загрузка организаций, подключений и прав, затем проверка прав при каждом действии |
| [Bank adapters](../financebot/banks.py) | Fixed official API hosts, credential files, allowed accounts, provider-specific acquisition of balances, payments received and statements / Официальные адреса API, файлы учётных данных, разрешённые счета, получение остатков, поступлений и выписок |
| [Demo ledger](../financebot/demo.py) and [demo menus](../financebot/demo_ui.py) | Separate synthetic source for the CLI and Telegram demo. Personal menu edits live in memory / Отдельный синтетический источник. Изменения меню хранятся в памяти отдельно для каждого пользователя |
| [Reports](../financebot/exports.py) and [demo documents](../financebot/demo_documents.py) | Build documents in memory, using supported report formats; the CLI writes files on request / Формирование документов в памяти. CLI записывает файл по запросу |
| [Glossary help](../financebot/help.py) | Built-in text and an optional fixed-prompt OpenAI request / Встроенная справка и опциональный фиксированный запрос к OpenAI |

## Add a bank adapter / Добавление адаптера

1. Study the provider's official account, balance, and statement APIs. Keep only the read permissions and approved hosts needed by your adapter.
2. Implement account and balance retrieval using the models in [core.py](../financebot/core.py), with explicit account allowlists. Add income summaries and an export method for the formats you support. If your adapter offers a different activity view, wire that behavior into [bot.py](../financebot/bot.py), as the Alfa-Bank menu does.
3. Register the adapter in `create_provider`. Document its configuration, supported endpoints and limits in [banks.md](banks.md). Use file-based credentials and provider TLS verification.
4. Add tests with synthetic responses. Cover account filtering, currencies, parsing, pagination or date limits, and failure cases. Test menu access and file delivery at the [Telegram transport](../tests/test_financebot.py).

1. Изучите официальные API счетов, остатков и выписок. Оставьте требуемые разрешения на чтение и доверенные адреса.
2. Реализуйте получение счетов и остатков на моделях [core.py](../financebot/core.py). Добавьте явный список разрешённых счетов, сводку по поступлениям и получение поддерживаемых форматов. Для специального сценария просмотра предусмотрите отдельное меню, как в адаптере Альфа-Банка.
3. Зарегистрируйте адаптер в `create_provider`. Опишите конфигурацию, методы и ограничения в [banks.md](banks.md). Учётные данные передавайте через защищённые файлы и проверяйте TLS.
4. Используйте синтетические ответы в тестах фильтрации счетов, валют, пагинации или периодов и ошибок. Проверьте права в меню и отправку файлов через [Telegram-транспорт](../tests/test_financebot.py).

## Adapt the interface / Изменение интерфейса

Text and button labels for real connections live in [bot.py](../financebot/bot.py); demo screens live in [demo_ui.py](../financebot/demo_ui.py). Extend menu handlers together with their permission checks and add tests for the new routes. Keep bank-specific claims distinct from demo-only features.

Подписи и кнопки рабочих подключений находятся в [bot.py](../financebot/bot.py), экраны демо — в [demo_ui.py](../financebot/demo_ui.py). При добавлении пунктов меню обновляйте проверки прав и тесты маршрутов. Доступность функций указывайте отдельно для рабочих подключений и демо.
