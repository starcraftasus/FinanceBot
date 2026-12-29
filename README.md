# FinanceBot

Open Source Financial Assistant · v1.0.0 release candidate

FinanceBot is a self-hosted Telegram assistant for bank balances and cash movement. The Russian-language demo runs offline with synthetic data.

[Русский](README.ru.md) · [Installation](docs/install.md) · [Bank integrations](docs/banks.md) · [Security](SECURITY.md)

## Demo

Four fictional organizations each have three bank connections named Т-Бизнес, СберБизнес and Альфа-Бизнес. Each connection has its own 180-day transaction history, a RUB account and a foreign-currency account. Balances, turnover and reports use the same ledger. Totals are shown separately by currency.

- **Analytics.** View balances, compare organizations, and view incoming and outgoing cash and chart daily balances over a selected period.
- **Documents.** Download PDF, CSV, XLSX and RUB-only 1C exchange TXT for one account, one bank, one organization or all organizations you can export. Demo documents are marked «ДЕМО — НЕ БАНКОВСКИЙ ДОКУМЕНТ» (demo, not a bank document).
- **Customization.** Users with export grants can add, rename and remove demo organizations and banks, and reset their own demo workspace. Edits last until the bot restarts.
- **AI assistant.** Scripted answers explain synthetic balances and week-to-date activity. Core features run without OpenAI.

```sh
docker compose build demo
docker compose run --rm demo
```

Run `python -m financebot demo` for the local preview after installing dependencies. [Installation and document export examples](docs/install.md)

## Demo screens

These local previews use the bot's text, buttons and charts.

<table><tr>
<td><img src="docs/demo-menu.png" width="370" alt="Total balances and organization list"></td>
<td><img src="docs/demo-income.png" width="370" alt="Cash flow and charts split by currency"></td>
</tr></table>

[Organization](docs/demo-organization.png) · [Bank](docs/demo-bank.png) · [Accounts](docs/demo-balance.png) · [Operations](docs/demo-operations.png) · [Comparison](docs/demo-compare.png) · [Formats](docs/demo-documents.png) · [Periods](docs/demo-period.png) · [Assistant](docs/demo-assistant.png) · [Add a bank](docs/demo-edit.png)

## Real integrations

| Source | Supported operations |
| --- | --- |
| T-Business | Account balances, weekly incoming payments, local PDF and CSV reports |
| SberBusiness | Account balances, daily and weekly incoming payments, bank-issued PDF and 1C |
| Alfa-Business | Alfa-Bank sandbox only. Balances and up to ten operations from today's first page |

Telegram uses private chats and checks the user's grant for each organization. See [LICENSE](LICENSE) for release-candidate licensing and [third-party notices](docs/third-party.md) for runtime components.
