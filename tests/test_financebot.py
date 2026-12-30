"""Проверки FinanceBot без внешних API."""

import json
import os
import tempfile
import unittest
from collections.abc import MutableMapping
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from financebot.banks import (
    ALFA,
    SBER,
    TBANK,
    Alfa,
    BankHTTP,
    Sber,
    TBank,
    sber_download,
)
from financebot.bot import Bot, chunk_lines
from financebot.core import DataError, bounds, sums
from financebot.exports import cell
from financebot.help import HELP, PROMPT, explanation
from financebot.settings import load
from financebot.telegram import Telegram
from tests import present

TODAY = date(2026, 12, 30)
ACCOUNT = "0" * 19 + "1"  # Synthetic HTTP fixture only.
OTHER = "0" * 19 + "2"


def fixture_config(
    config: dict[str, object],
    environ: MutableMapping[str, str],
    directory: str,
) -> None:
    """Записать синтетическую конфигурацию во временный каталог."""
    path = Path(directory) / "settings.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    environ["FINANCEBOT_CONFIG"] = str(path)


class DemoTest(unittest.TestCase):
    """Проверки меню, прав и состояния демонстрационного режима."""

    def setUp(self) -> None:
        """Подготовить разрешения и фиксированную дату для тестов."""
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.settings = load()
        self.settings.grants = {
            1: {"demo1": "exporter"},
            2: {"demo2": "viewer"},
        }
        self.bot = Bot(self.settings, lambda: TODAY)

    def test_default_deny_and_four_organizations(self) -> None:
        """Проверить стартовый запрет доступа и исходные организации."""
        self.assertFalse(load().grants)
        self.assertEqual(
            list(self.settings.organizations),
            ["demo1", "demo2", "demo3", "demo4"],
        )
        self.assertEqual(
            [org.name for org in self.settings.organizations.values()],
            ["ООО «Тест 1»", "ООО «Тест 2»", "ООО «Тест 3»", "ИП «Тест 4»"],
        )
        self.assertIn("закрыт", self.bot.route(3, "home").text)

    @patch(
        "requests.sessions.Session.request",
        side_effect=AssertionError("unexpected network call"),
    )
    def test_demo_menu_and_reports_are_offline(self, http: Mock) -> None:
        """Пройти меню и выгрузки без обращения к сети."""
        home = self.bot.route(1, "home")
        org = self.bot.route(1, dict(home.buttons)["ООО «Тест 1»"])
        self.assertEqual(
            [label for label, _ in org.buttons[-4:]],
            ["Т-Бизнес", "СберБизнес", "Альфа-Бизнес", "➕ Добавить банк"],
        )
        bank = self.bot.route(1, dict(org.buttons)["Т-Бизнес"])
        accounts = self.bot.route(1, dict(bank.buttons)["📄 Документы банка"])
        formats = self.bot.route(1, dict(accounts.buttons)["Все счета банка"])
        for label, callback in formats.buttons[:-1]:
            periods = self.bot.route(1, callback)
            screen = self.bot.route(1, dict(periods.buttons)["Эта неделя"])
            self.assertTrue(screen.allow_download)
            signature = {
                "PDF": b"%PDF-",
                "CSV": b"\xef\xbb\xbf",
                "XLSX": b"PK",
                "TXT для 1С · RUB": b"1CClientBankExchange",
            }[label]
            self.assertTrue(
                present(screen.document).data.startswith(signature)
            )
        chart = self.bot.route(1, "run:analytics:demo1:tbank:all:week").photo
        self.assertTrue(present(chart).data.startswith(b"\x89PNG"))
        self.assertIn("без генерации OpenAI", self.bot.route(1, "help").text)
        self.assertIn("изменение", self.bot.route(1, "assistant:week").text)
        http.assert_not_called()

    def test_callback_rechecks_tenant_and_role(self) -> None:
        """Отклонить действия без доступа к организации или выгрузке."""
        for action in (
            "bank:demo1:tbank",
            "run:analytics:demo1:tbank:all:week",
            "run:csv:demo2:tbank:all:week",
            "format:all:all:all",
            "name:new:0",
            "brand:demo2:new:tbank",
            "reset:yes",
        ):
            result = self.bot.route(2, action)
            self.assertTrue(
                "недоступ" in result.text or "правом выгрузки" in result.text
            )
            self.assertIsNone(result.document)
        self.assertNotIn(
            "📄 Документы банка",
            dict(self.bot.route(2, "bank:demo2:tbank").buttons),
        )
        self.settings.grants[3] = {"demo1": "exporter", "demo2": "viewer"}
        screen = self.bot.route(3, "run:csv:all:all:all:week")
        exported = present(screen.document).data.decode("utf-8-sig")
        self.assertIn("ООО «Тест 1»", exported)
        self.assertNotIn("ООО «Тест 2»", exported)

    def test_demo_editing_and_reset_are_personal(self) -> None:
        """Проверить изоляцию изменений демо и восстановление набора."""
        self.settings.grants[3] = {"demo1": "exporter"}
        add = self.bot.route(1, "addorg")
        name, action = add.buttons[0]
        self.assertIn(name, self.bot.route(1, action).text)
        ws = present(present(self.bot.demo).workspace(1))
        slug = next(key for key in ws.organizations if key != "demo1")
        rename = self.bot.route(1, f"editorg:{slug}")
        new, action = rename.buttons[0]
        self.assertIn(new, self.bot.route(1, action).text)
        self.assertNotIn(new, self.bot.route(3, "home").text)
        add = self.bot.route(1, "addbank:demo1")
        self.bot.route(1, add.buttons[0][1])
        org = self.bot.route(1, "org:demo1")
        self.assertIn("Т-Бизнес · подключение 2", dict(org.buttons))
        _, bank_slug = dict(org.buttons)["Т-Бизнес · подключение 2"].rsplit(
            ":", 1
        )
        edit = self.bot.route(1, f"editbank:demo1:{bank_slug}")
        self.assertIn("СберБизнес", self.bot.route(1, edit.buttons[0][1]).text)
        confirm = self.bot.route(1, f"remove:demo1:{bank_slug}")
        self.assertIn("Удалить", dict(confirm.buttons))
        self.bot.route(1, dict(confirm.buttons)["Удалить"])
        self.assertEqual(len(ws.organizations["demo1"].banks), 3)
        confirm = self.bot.route(1, f"remove:{slug}")
        self.bot.route(1, dict(confirm.buttons)["Удалить"])
        self.assertNotIn(slug, ws.organizations)
        self.bot.route(1, "remove:demo1:tbank:yes")
        reset = self.bot.route(1, "reset")
        self.bot.route(1, reset.buttons[0][1])
        self.assertIn("Т-Бизнес", dict(self.bot.route(1, "org:demo1").buttons))
        self.assertEqual(len(self.settings.organizations["demo1"].banks), 3)

    def test_period_text_is_personal_and_validated(self) -> None:
        """Проверить изоляцию диалога ввода периода и границы дат."""
        self.bot.route(1, "run:xlsx:demo1:sber:all:custom")
        self.assertIsNone(self.bot.text(2, "01.12.2026 — 30.12.2026"))
        self.assertIn(
            "формате",
            present(self.bot.text(1, "31.11.2026 — 01.12.2026")).text,
        )
        self.assertIn(
            "Выберите даты",
            present(self.bot.text(1, "01.01.2026 — 01.12.2026")).text,
        )
        download = present(self.bot.text(1, "01.12.2026 — 30.12.2026"))
        self.assertTrue(present(download.document).data.startswith(b"PK"))
        self.assertIsNone(self.bot.text(1, "01.12.2026 — 30.12.2026"))
        self.bot.route(1, "run:analytics:demo1:all:all:custom")
        self.bot.route(1, "home")
        self.assertIsNone(self.bot.text(1, "01.12.2026 — 30.12.2026"))

    def test_demo_ignores_live_bank_configuration(self) -> None:
        """Убедиться, что демо не создаёт рабочие адаптеры."""
        with tempfile.TemporaryDirectory() as directory:
            fixture_config(
                {
                    "organizations": {
                        "arbitrary": {"banks": {"test": {"kind": "tbank"}}}
                    }
                },
                os.environ,
                directory,
            )
            with patch("financebot.banks.create_provider") as create:
                self.assertEqual(len(load().organizations), 4)
                create.assert_not_called()

    def test_invalid_access_grant_fails_closed(self) -> None:
        """Отклонить конфигурацию с неизвестной ролью."""
        with tempfile.TemporaryDirectory() as directory:
            fixture_config(
                {"access": {"1": {"demo1": "admin"}}}, os.environ, directory
            )
            with self.assertRaises(ValueError):
                load()

    def test_periods_currency_math_and_csv_cell_escaping(self) -> None:
        """Проверить границы периодов, суммы по валютам и ввод в CSV."""
        self.assertEqual(
            bounds("week", date(2026, 1, 1)),
            (date(2025, 12, 29), date(2026, 1, 1)),
        )
        self.assertEqual(
            bounds("yesterday", date(2026, 1, 1)), (date(2025, 12, 31),) * 2
        )
        self.assertEqual(
            sums(
                [
                    ("RUB", Decimal("0.1")),
                    ("RUB", Decimal("0.2")),
                    ("EUR", Decimal("0.2")),
                ]
            ),
            {"RUB": Decimal("0.3"), "EUR": Decimal("0.2")},
        )
        self.assertEqual(cell("\t=1+1"), "'=1+1")
        self.assertTrue(
            all(
                len(line) <= 3800
                for line in chunk_lines(("x" * 5000 + "\n") * 2)
            )
        )


class BanksTest(unittest.TestCase):
    """Контрактные проверки банковских адаптеров без внешней сети."""

    def test_tbank_account_filter_pagination_and_timezone(self) -> None:
        """Проверить счета, страницы Т-Бизнеса и часовой пояс."""
        http = Mock()
        adapter = TBank(
            http, {ACCOUNT}, ZoneInfo("Europe/Moscow"), sandbox=True
        )
        http.get.side_effect = [
            [
                {
                    "accountNumber": ACCOUNT,
                    "currency": "643",
                    "balance": {"balance": "21.30"},
                },
                {
                    "accountNumber": OTHER,
                    "currency": "978",
                    "balance": {"balance": "13.20"},
                },
            ],
            {
                "operations": [
                    {
                        "operationDate": "2026-12-29T22:00:00Z",
                        "typeOfOperation": "Credit",
                        "operationAmount": Decimal("0.10"),
                        "counterParty": {"name": "Условная мастерская"},
                    }
                ],
                "nextCursor": "page-two",
            },
            {
                "operations": [
                    {
                        "operationDate": "2026-12-30T00:00:00Z",
                        "typeOfOperation": "Credit",
                        "operationAmount": Decimal("0.20"),
                    },
                    {
                        "operationDate": "2026-12-30T00:05:00Z",
                        "typeOfOperation": "Debit",
                        "operationAmount": Decimal("0.50"),
                    },
                ]
            },
        ]
        accounts = adapter.accounts(TODAY)
        self.assertEqual([row.number for row in accounts], [ACCOUNT])
        self.assertEqual(
            adapter.balances(accounts, TODAY)[0].balance, Decimal("21.30")
        )
        income = adapter.incomes(accounts, TODAY, TODAY)
        self.assertEqual(
            (income[0].day, income[0].amount, income[0].count),
            (TODAY, Decimal("0.30"), 2),
        )
        self.assertEqual(
            http.get.call_args.args[0], TBANK + "/sandbox/api/v1/statement"
        )
        self.assertEqual(
            http.get.call_args.kwargs["params"]["cursor"], "page-two"
        )
        self.assertEqual(
            http.get.call_args.kwargs["params"]["from"],
            "2026-12-29T21:00:00+00:00",
        )
        http.get.side_effect = None
        http.get.return_value = {"operations": [], "nextCursor": "same"}
        with self.assertRaises(DataError):
            adapter.incomes(accounts, TODAY, TODAY)

    def test_sber_summaries_and_bank_generated_exports(self) -> None:
        """Сверить дневные обороты и получение файлов СберБизнеса."""
        http = Mock()
        http.get.side_effect = [
            {
                "accounts": [
                    {
                        "number": ACCOUNT,
                        "currencyCode": "810",
                        "openDate": TODAY.isoformat(),
                    }
                ]
            },
            {"closingBalance": "22.13"},
            {"creditTurnover": "9.83", "creditTransactionsNumber": 1},
            {"id": "test-task"},
            {"state": "EXECUTED", "url": "/v1/statement/download/test-file"},
            b"1CClientBankExchange\r\n",
            {"id": "another-task"},
            {"state": "EXECUTED", "url": "/v1/statement/download/test-pdf"},
            b"%PDF-1.7\n",
        ]
        adapter = Sber(http, {ACCOUNT})
        accounts = adapter.accounts(TODAY)
        self.assertEqual(
            adapter.balances(accounts, TODAY)[0].balance, Decimal("22.13")
        )
        self.assertEqual(
            adapter.incomes(accounts, TODAY, TODAY)[0].amount, Decimal("9.83")
        )
        self.assertTrue(
            adapter.export(accounts, TODAY, TODAY, "1c").name.endswith(".txt")
        )
        self.assertTrue(
            adapter.export(accounts, TODAY, TODAY, "pdf").name.endswith(".pdf")
        )
        self.assertEqual(
            http.get.call_args.args[0],
            SBER + "/v1/statement/download/test-pdf",
        )
        with self.assertRaises(DataError):
            sber_download(
                "https://example.invalid/v1/statement/download/test-file"
            )
        with self.assertRaises(DataError):
            sber_download("/v1/statement/download/test-file?query=1")

    def test_sber_period_limit_and_zip(self) -> None:
        """Проверить ограничение периода и содержимое ZIP."""
        from datetime import timedelta

        from financebot.core import Account

        adapter = Sber(Mock(), {ACCOUNT})
        items = [Account(ACCOUNT, "RUB")]
        with self.assertRaises(DataError):
            adapter.export(items, TODAY - timedelta(days=31), TODAY, "pdf")
        with patch.object(
            adapter, "bank_file", return_value=(b"%PDF-1.7", "pdf")
        ):
            archive = adapter.export(
                items, TODAY - timedelta(days=1), TODAY, "pdf"
            )
        with ZipFile(BytesIO(archive.data)) as zipped:
            self.assertEqual(len(zipped.namelist()), 2)
            self.assertIsNone(zipped.testzip())

    def test_alfa_only_sandbox_and_limited_first_page(self) -> None:
        """Проверить адрес песочницы и предел отображаемых операций."""
        http = Mock()
        http.get.side_effect = [
            {
                "accounts": [
                    {
                        "number": ACCOUNT,
                        "currencyCode": "643",
                        "amountBalance": "12.25",
                    }
                ]
            },
            {
                "transactions": [
                    {
                        "direction": "CREDIT",
                        "amount": {"amount": 1},
                        "paymentPurpose": "Учебная оплата",
                    }
                ]
                * 16
            },
        ]
        adapter = Alfa(http, {ACCOUNT})
        accounts = adapter.accounts(TODAY)
        self.assertEqual(
            adapter.balances(accounts, TODAY)[0].balance, Decimal("12.25")
        )
        self.assertEqual(len(adapter.recent(accounts[0], TODAY)), 10)
        self.assertTrue(
            all(
                call.args[0].startswith(ALFA)
                for call in http.get.call_args_list
            )
        )

    def test_http_checks_status_without_exposing_provider_response(
        self,
    ) -> None:
        """Скрыть ответ банка при отказе в доступе."""
        with (
            patch("financebot.banks.read_secret", return_value="placeholder"),
            patch("financebot.banks.requests.Session") as session,
        ):
            http_session = session.return_value.__enter__.return_value
            response = http_session.get.return_value.__enter__.return_value
            response.status_code = 403
            with self.assertRaisesRegex(DataError, "права"):
                BankHTTP("ignored").get(TBANK)
            response.iter_content.assert_not_called()
            self.assertFalse(
                session.return_value.__enter__.return_value.get.call_args.kwargs[
                    "allow_redirects"
                ]
            )


class TransportTest(unittest.TestCase):
    """Проверки команд и отправки файлов через подставной API."""

    def setUp(self) -> None:
        """Подготовить разрешения и фиксированную дату для тестов."""
        with patch.dict(os.environ, {}, clear=True):
            settings = load()
        settings.grants = {1: {"demo1": "exporter"}}
        self.bot = Bot(settings, lambda: TODAY)
        self.telegram = Telegram("0" * 5 + ":" + "x" * 20)
        self.addCleanup(self.telegram.close)
        api_patch = patch.object(self.telegram, "api")
        self.telegram_api = api_patch.start()
        self.addCleanup(api_patch.stop)

    def test_private_chat_and_cross_user_callbacks(self) -> None:
        """Проверить личные чаты, отправителя кнопки и права."""
        base = {"from": {"id": 1}, "text": "/start"}
        for chat in [{"type": "group", "id": 1}, {"type": "private", "id": 2}]:
            self.telegram.update(self.bot, {"message": {**base, "chat": chat}})
        self.telegram_api.assert_not_called()
        self.telegram.update(
            self.bot,
            {"message": {**base, "chat": {"type": "private", "id": 1}}},
        )
        data = self.telegram_api.call_args.args[1]
        self.assertTrue(data["protect_content"])
        self.assertEqual(
            data["reply_markup"]["inline_keyboard"][-2][0]["callback_data"],
            "org:demo1",
        )
        self.assertEqual(
            data["reply_markup"]["inline_keyboard"][-1][0]["style"], "primary"
        )
        call = {
            "id": "callback",
            "data": "run:csv:demo1:tbank:all:week",
            "from": {"id": 2},
            "message": {"chat": {"id": 2, "type": "private"}},
        }
        self.telegram.update(self.bot, {"callback_query": call})
        self.assertIn("закрыт", self.telegram_api.call_args.args[1]["text"])
        call["from"] = {"id": 1}
        call["message"] = {"chat": {"id": 1, "type": "private"}}
        self.telegram.update(self.bot, {"callback_query": call})
        self.assertEqual(self.telegram_api.call_args.args[0], "sendDocument")
        self.assertEqual(
            self.telegram_api.call_args.args[1]["protect_content"], "false"
        )

    def test_transport_sends_each_format_as_a_downloadable_attachment(
        self,
    ) -> None:
        """Проверить отправку вложений всех форматов демо."""
        chat = {"id": 1, "type": "private"}
        for fmt, extension in (
            ("pdf", ".pdf"),
            ("csv", ".csv"),
            ("xlsx", ".xlsx"),
            ("1c", ".txt"),
        ):
            callback = {
                "id": "download",
                "data": f"run:{fmt}:demo1:tbank:all:week",
                "from": {"id": 1},
                "message": {"chat": chat},
            }
            self.telegram.update(self.bot, {"callback_query": callback})
            method, data, files = self.telegram_api.call_args.args
            self.assertEqual(method, "sendDocument")
            self.assertEqual(data["protect_content"], "false")
            filename, payload = files["document"]
            self.assertTrue(filename.endswith(extension))
            self.assertGreater(len(payload), 300)

    def test_upload_failure_has_a_user_message(self) -> None:
        """Показать пользователю сбой отправки файла."""
        from financebot.telegram import TelegramError

        def api(method: str, *_: object) -> None:
            """Имитировать отказ Telegram при отправке файла."""
            if method == "sendDocument":
                raise TelegramError()

        self.telegram_api.side_effect = api
        screen = self.bot.route(1, "run:pdf:demo1:tbank:all:week")
        with self.assertRaises(TelegramError):
            self.telegram.publish(1, screen)
        self.assertIn(
            "Не удалось отправить файл",
            self.telegram_api.call_args.args[1]["text"],
        )

    def test_custom_telegram_dates_deliver_a_document(self) -> None:
        """Пройти ввод произвольного периода и доставку вложения."""
        chat = {"id": 1, "type": "private"}
        self.bot.route(1, "run:xlsx:demo1:all:all:custom")
        self.telegram.update(
            self.bot,
            {
                "message": {
                    "from": {"id": 1},
                    "chat": chat,
                    "text": "15.12.2026 — 30.12.2026",
                }
            },
        )
        self.assertEqual(self.telegram_api.call_args.args[0], "sendDocument")
        self.bot.route(1, "run:analytics:demo1:all:all:custom")
        self.telegram.update(
            self.bot,
            {
                "message": {
                    "from": {"id": 1},
                    "chat": chat,
                    "text": "15.12.2026 — 30.12.2026",
                }
            },
        )
        self.assertEqual(self.telegram_api.call_args.args[0], "sendPhoto")

    def test_live_menus_keep_the_existing_bank_export_and_protection(
        self,
    ) -> None:
        """Сохранить меню рабочего банка и защиту выписки."""
        from financebot.core import Document
        from financebot.settings import Organization

        with patch.dict(os.environ, {}, clear=True):
            settings = load()
        http = Mock()
        adapter = TBank(http, {ACCOUNT}, ZoneInfo("UTC"))
        http.get.return_value = [
            {
                "accountNumber": ACCOUNT,
                "currency": "643",
                "balance": {"balance": "21.30"},
            }
        ]
        settings.demo = False
        settings.organizations = {
            "test": Organization("Учебная организация", {"main": adapter})
        }
        settings.grants = {1: {"test": "exporter"}}
        bot = Bot(settings, lambda: TODAY)
        self.assertIn("Т-Бизнес", dict(bot.route(1, "org:test").buttons))
        self.assertIn("21,30 RUB", bot.route(1, "balance:test:main").text)
        with patch.object(
            adapter, "export", return_value=Document("test.csv", b"fixture")
        ):
            screen = bot.route(1, "file:test:main:all:csv:week")
            self.telegram.publish(1, screen)
        self.assertEqual(
            self.telegram_api.call_args.args[1]["protect_content"], "true"
        )

    def test_optional_openai_only_receives_predefined_help_prompt(
        self,
    ) -> None:
        """Сверить запрос к OpenAI и локальную справку."""
        with (
            patch("financebot.help.read_secret", return_value="placeholder"),
            patch("financebot.help.requests.Session") as session,
        ):
            post = session.return_value.__enter__.return_value.post
            post.return_value.status_code = 200
            post.return_value.json.return_value = {
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": "Справка"}
                        ],
                    }
                ]
            }
            self.assertIn("OpenAI", explanation("fake-file", "chosen-model"))
            self.assertEqual(post.call_args.kwargs["json"]["input"], PROMPT)
            self.assertIs(post.call_args.kwargs["json"]["store"], False)
            post.return_value.status_code = 429
            self.assertEqual(explanation("fake-file", "chosen-model"), HELP)


if __name__ == "__main__":
    unittest.main()
