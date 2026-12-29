# FinanceBot

Open Source Financial Assistant · v1.0.0 release candidate

FinanceBot is a self-hosted Telegram assistant for viewing bank balances, weekly incoming payments, and transaction reports. The Telegram interface is in Russian. The offline demo runs with synthetic data for four organizations and needs no accounts, credentials, or network.

[Русский](README.ru.md) · [Installation](docs/install.md) · [Bank integrations](docs/banks.md) · [Security](SECURITY.md)

## Try the demo

```sh
docker compose build demo
docker compose run --rm demo
```

With a local Python 3.12 installation and Cairo, run `python -m financebot demo` after installing the locked dependencies. The CLI can also write synthetic PDF and CSV reports. See [installation and examples](docs/install.md).

<table><tr>
<td><img src="docs/demo-menu.png" width="370" alt="Offline demo showing the four synthetic organizations"></td>
<td><img src="docs/demo-income.png" width="370" alt="Offline demo showing incoming payments split by currency"></td>
</tr></table>

The images show the actual bot menu and report content rendered locally with synthetic data.

## Features

| Source | Balances | Activity | Reports |
| --- | --- | --- | --- |
| Demo | By account and currency | Weekly incoming payments | Synthetic PDF and CSV |
| T-Bank Business | By account and currency | Weekly incoming payments | Local PDF and CSV |
| SberBusiness | By account and currency | Daily and weekly incoming totals | Bank-issued PDF and 1C, plus ZIP for multiple files |
| Alfa-Bank sandbox | By account and currency | Up to ten of today's operations from the first page | Via Telegram messages |

Reports support account selection and calendar periods. Bank-specific limits are in the [integration guide](docs/banks.md). Your Telegram bot runs in private chats with organization-level grants for viewing and exporting. Optional OpenAI help explains report terminology from a fixed prompt. The help falls back to local text.

See [LICENSE](LICENSE) for release-candidate licensing status and [third-party notices](docs/third-party.md) for runtime components.
