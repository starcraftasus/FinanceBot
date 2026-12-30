# FinanceBot

![FinanceBot. Business banking data for accounting in Telegram](docs/media/banner-en.png)

![Linux · Python 3.12 · Docker Compose · offline demo · v1.0.0 RC](docs/media/badges.png)

[Русский](README.ru.md) · [Installation and operations](docs/install.md) · [Bank APIs](docs/banks.md) · [Security](SECURITY.md)

[Who it helps](#who-it-helps) · [Features](#features) · [Bank integrations](#bank-integrations) · [Try the demo](#try-financebot-without-bank-credentials) · [Privacy](#privacy-and-access-control) · [Configuration](#configuration-and-architecture) · [Community](#community-and-licensing) · [From the author](#from-the-author)

**Business banking data for accounting in Telegram.** FinanceBot saves time on routine collection of bank information for bookkeeping, financial monitoring, and document workflows. It brings authorized accounts from several banks and organizations into one private chat, where your team can check balances and incoming payments and retrieve statements or reports.

FinanceBot runs on your server and accesses official bank APIs with the account holders’ permission. Available data depends on the bank adapter and permissions granted to each connection. Payment initiation and bookkeeping entries stay in your existing banking and accounting systems.

## Who it helps

| Audience | Workflow |
| --- | --- |
| Accountants | Choose an organization, bank, and account, then retrieve the file for a given period |
| Accounting outsourcing firms | Separate access by client organization and grant export access to the staff who need it |
| Financial specialists | Check balances by currency and review incoming payments for supported accounts |
| Entrepreneurs and business leaders | Open the organizations available to you in Telegram and check a specific account |

## Features

| Task | How it works |
| --- | --- |
| Organizations and connections | Configure the bank, API credentials, and allowed accounts for each connection. Users see only the organizations they have access to |
| Balances and multi-currency accounts | View balances by account. Totals stay in their original currencies, with no conversion |
| Incoming payments and transaction history | T-Business and SberBusiness show current-week incoming payments. The Alfa-Bank sandbox lists up to ten transactions from today's first page. T-Business reports include transactions for the selected period |
| Statements and reports | FinanceBot generates PDF and CSV reports for T-Business. It retrieves bank-issued PDF and 1C exchange files from SberBusiness and bundles multiple files in a ZIP |
| Periods | Today, yesterday, current week, month, and year for T-Business and SberBusiness downloads. Bank-specific size and time limits apply |
| Access control | A `viewer` can read available data. An `exporter` can also request files. Assign a role to each Telegram user for each organization |
| Demo financial analytics | Compare organizations, check balances by currency, review incoming and outgoing cash, and chart daily balances. Choose the last 90 days or a custom range within the 180-day window |
| Demo documents | PDF, CSV, XLSX, and RUB-only 1C exchange TXT for one account, a bank, an organization, or all organizations you can export. Files are marked as demo documents |
| Assistant and help | Scripted demo answers use synthetic balances and activity. An optional OpenAI help button sends a fixed glossary prompt. Bank data stays out of that request |

[Menus and access checks](financebot/bot.py) · [Demo implementation](financebot/demo_ui.py) · [Demo document generation](financebot/demo_documents.py)

## Bank integrations

| Connection | Data and documents | Adapter status |
| --- | --- | --- |
| T-Business | Accounts and balances, paginated confirmed transactions, current-week incoming payments, FinanceBot PDF and CSV reports | Production and sandbox endpoints |
| SberBusiness | Daily closing balances, daily and week-to-date incoming totals, bank-issued PDF and 1C files | Production endpoint with OAuth and an mTLS client certificate |
| Alfa-Business | Account balances and up to ten transactions from the first page for the selected account today | Alfa-Bank sandbox only, with no statement downloads |

API contracts are tested with synthetic responses. End-to-end verification for each adapter requires independently authorized test accounts and credentials.

[Setup, limits, and official bank documentation](docs/banks.md) · [Adapter source](financebot/banks.py)

## Try FinanceBot without bank credentials

The demo contains four fictional organizations, each with three connections and two accounts per connection. Balances and turnover use the same synthetic transaction history. In the Telegram demo, users with export grants can add, rename, delete, and reset their own demo organizations and banks. Changes last until the bot restarts.

1. **Check an account.** Select an organization and bank, then open accounts and balances.
2. **Review cash movement.** Choose analytics and a period to see incoming payments, expenses, and balances by currency.
3. **Generate a document.** Select an account or group of accounts, format, and period to obtain a sample file.

<table><tr>
<td><img src="docs/demo-menu.png" width="370" alt="Main menu with synthetic organizations"></td>
<td><img src="docs/demo-income.png" width="370" alt="Cash flow and daily balances by currency"></td>
</tr></table>

[Animated walkthrough](docs/media/walkthrough.gif) · [Organizations and banks](docs/demo-organization.png) · [Bank menu](docs/demo-bank.png) · [Balances](docs/demo-balance.png) · [Transactions](docs/demo-operations.png) · [Comparison](docs/demo-compare.png) · [Formats](docs/demo-documents.png) · [Periods](docs/demo-period.png) · [Assistant](docs/demo-assistant.png) · [Add a bank](docs/demo-edit.png)

<details>
<summary>Play the four-step walkthrough</summary>

![Play the four-step walkthrough](docs/media/walkthrough.gif)

</details>

[Access configuration example](docs/media/access.png) · [Bank connection configuration example](docs/media/settings.png) · [Sample documents](docs/examples/README.md)

The previews use synthetic data. Administrators manage permissions and real bank connections through configuration.

### Quick start

From your local checkout, start the demo with Docker Compose v2.

```sh
docker compose build demo
docker compose run --rm demo
```

Image builds download dependencies. The demo container runs without network access. The Python installation uses Linux, Python 3.12, Cairo, and DejaVu Sans. Once dependencies are installed, run `python -m financebot demo`.

[Python installation, setting up your Telegram bot, and export examples](docs/install.md)

## Privacy and access control

The deployment administrator keeps the configuration, tokens, and certificates in a restricted directory on their own server. Project maintainers never need your bank credentials. The bot uses private chats and checks the user's Telegram ID and organization grants for each operation. Administrators grant and revoke permissions in configuration, then restart their FinanceBot instance.

| Service | Data it receives |
| --- | --- |
| Telegram Bot API | Requests to send results and files to a private chat. Financial details shown in the chat pass through Telegram |
| Official bank API | Connection credentials and authorized query parameters, including account and dates where needed. Adapters use client certificates where required |
| OpenAI, if glossary help is enabled | A fixed prompt about financial terms. The request excludes user text, IDs, balances, and statements |
| Offline demo | Runs locally with synthetic data. The Telegram demo uses a dedicated bot token |

[Deployment security and vulnerability reporting](SECURITY.md)

## Configuration and architecture

| What to customize | Where |
| --- | --- |
| Organization names and count, banks, allowed accounts, time zone | `private/settings.json`. Authorized users can also edit synthetic demo organizations and banks through demo menus |
| First user and team permissions | The `access` section of `private/settings.json` |
| Telegram bot token, startup, and container user | Protected token file, environment variables, and `docker-compose.yml` |
| OpenAI help | `OPENAI_API_KEY_FILE` and `OPENAI_MODEL` |
| Interface text and menus, adapters, and new formats | Source code and contract tests |

```mermaid
flowchart LR
    U["User"] <--> T["Telegram Bot API"]
    T <--> F["FinanceBot · private chat and access checks"]
    C["Local configuration and secrets"] --> F
    F <--> B["Official bank APIs"]
    F --> D["Synthetic demo source"]
    F -. "Fixed help prompt" .-> O["Optional OpenAI"]
    L["Offline CLI"] --> D
```

The Python application separates Telegram transport, access checks, bank data, and document generation. The adapter factory is `create_provider`. Custom adapters can build on explicit account allowlists and synthetic contract tests.

[Extending FinanceBot](docs/architecture.md) · [Updates, backups, and troubleshooting](docs/install.md)

## Community and licensing

FinanceBot was developed to simplify collecting bank information for accounting and finance teams. AI tools assisted with code, tests, documentation, and visual assets.

Use synthetic examples when proposing improvements or reporting bugs. After publication, GitHub Issues and pull requests will provide a place to contribute, and a GitHub star can help others discover the project. Report vulnerabilities through a private channel. [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

**Ideas for discussion.** Additional adapters and accounting export formats, consolidated analytics for real connections, and import validation against more 1C configurations. These are future ideas outside the current release candidate.

**License.** FinanceBot is a v1.0.0 release candidate. MIT is proposed for the project source, pending approval from the copyright holder. [License status](LICENSE) · [Third-party notices](docs/third-party.md)

### From the author

FinanceBot is my first independent project as I learn programming and software development.

Working on it gave me a chance to put what I’d learned into practice, explore modern technologies, and build a tool that can make a real difference for people.

I believe good tools should be available to everyone. That’s why I decided to make FinanceBot open source and free to use.

I welcome constructive feedback, ideas for improving the project, and contributions from the developer community.

If FinanceBot saves someone even a few hours of work, it will have been worth building.

To me, this project is more than code. It’s my first important step in my professional development.

Thank you to everyone who takes an interest in the project!

Best regards, Alexey.
