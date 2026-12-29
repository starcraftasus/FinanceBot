from datetime import date
from decimal import Decimal
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from financebot.banks import ALFA, SBER, TBANK, Alfa, BankHTTP, Sber, TBank, sber_download
from financebot.bot import Bot, chunk_lines
from financebot.core import DataError, bounds, sums
from financebot.exports import cell
from financebot.help import HELP, PROMPT, explanation
from financebot.settings import load
from financebot.telegram import Telegram

TODAY = date(2026, 12, 30)
ACCOUNT = "0" * 19 + "1"  # Synthetic HTTP fixture only.
OTHER = "0" * 19 + "2"


def fixture_config(config, environ, directory):
    path = Path(directory) / "settings.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    environ["FINANCEBOT_CONFIG"] = str(path)


class DemoTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.settings = load()
        self.settings.grants = {1: {"demo1": "exporter"}, 2: {"demo2": "viewer"}}
        self.bot = Bot(self.settings, lambda: TODAY)

    def test_default_deny_and_four_organizations(self):
        self.assertFalse(load().grants)
        self.assertEqual(list(self.settings.organizations), ["demo1", "demo2", "demo3", "demo4"])
        self.assertEqual([org.name for org in self.settings.organizations.values()],
                         ["ООО «Тест 1»", "ООО «Тест 2»", "ООО «Тест 3»", "ИП «Тест 4»"])
        self.assertIn("закрыт", self.bot.route(3, "home").text)

    @patch("requests.sessions.Session.request", side_effect=AssertionError("unexpected network call"))
    def test_menu_to_pdf_and_csv_never_contacts_external_apis(self, http):
        path = self.bot.route(1, "home")
        path = self.bot.route(1, path.buttons[0][1])
        path = self.bot.route(1, path.buttons[0][1])
        self.assertIn("39 500.35 RUB", self.bot.route(1, path.buttons[0][1]).text)
        income = self.bot.route(1, path.buttons[1][1]).text
        self.assertIn("3 000.50 RUB", income)
        self.assertIn("30.50 EUR", income)
        path = self.bot.route(1, path.buttons[2][1])
        path = self.bot.route(1, path.buttons[-2][1])
        for fmt, callback in path.buttons[:2]:
            periods = self.bot.route(1, callback)
            self.assertEqual(len(periods.buttons), 6)
            data = self.bot.route(1, periods.buttons[2][1]).document.data
            if fmt == "PDF":
                self.assertTrue(data.startswith(b"%PDF-"))
            else:
                csv = data.decode("utf-8-sig")
                self.assertIn("Мастерская Картонная Орбита", csv)
                self.assertIn(";1500.25;", csv)
                self.assertIn(";;750.10", csv)
        self.assertEqual(self.bot.route(1, "help").text, HELP)
        http.assert_not_called()

    def test_callback_rechecks_tenant_role_and_account(self):
        bank = self.bot.route(2, "bank:demo2:demo")
        self.assertEqual(len(bank.buttons), 3)
        for action in ("bank:demo1:demo", "incomes:demo1:demo", "file:demo1:demo:all:pdf:week",
                       "file:demo2:demo:all:csv:week"):
            self.assertIn("недоступно", self.bot.route(2, action).text)
        menu = self.bot.route(1, "account:demo1:demo")
        key = menu.buttons[0][1].split(":")[-1]
        other_bot = Bot(self.settings, lambda: TODAY)
        self.assertIn("недоступен", other_bot.route(1, f"file:demo1:demo:{key}:csv:week").text)
        self.assertIn("недоступно", self.bot.route(1, "file:demo1:demo:all:unsupported:week").text)

    def test_demo_ignores_live_bank_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture_config({"organizations": {"arbitrary": {"banks": {"test": {"kind": "tbank"}}}}},
                           os.environ, directory)
            with patch("financebot.banks.create_provider") as create:
                self.assertEqual(len(load().organizations), 4)
                create.assert_not_called()

    def test_invalid_access_grant_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture_config({"access": {"1": {"demo1": "admin"}}}, os.environ, directory)
            with self.assertRaises(ValueError):
                load()

    def test_periods_currency_math_and_csv_cell_escaping(self):
        self.assertEqual(bounds("week", date(2026, 1, 1)), (date(2025, 12, 29), date(2026, 1, 1)))
        self.assertEqual(bounds("yesterday", date(2026, 1, 1)), (date(2025, 12, 31),) * 2)
        self.assertEqual(sums([("RUB", Decimal("0.1")), ("RUB", Decimal("0.2")),
                               ("EUR", Decimal("0.2"))]), {"RUB": Decimal("0.3"), "EUR": Decimal("0.2")})
        self.assertEqual(cell("\t=1+1"), "'=1+1")
        self.assertTrue(all(len(line) <= 3800 for line in chunk_lines(("x" * 5000 + "\n") * 2)))


class BanksTest(unittest.TestCase):
    def test_tbank_account_filter_pagination_and_timezone(self):
        http = Mock()
        adapter = TBank(http, {ACCOUNT}, ZoneInfo("Europe/Moscow"), sandbox=True)
        http.get.side_effect = [
            [{"accountNumber": ACCOUNT, "currency": "643", "balance": {"balance": "21.30"}},
             {"accountNumber": OTHER, "currency": "978", "balance": {"balance": "13.20"}}],
            {"operations": [{"operationDate": "2026-12-29T22:00:00Z", "typeOfOperation": "Credit",
                             "operationAmount": Decimal("0.10"), "counterParty": {"name": "Условная мастерская"}}],
             "nextCursor": "page-two"},
            {"operations": [{"operationDate": "2026-12-30T00:00:00Z", "typeOfOperation": "Credit",
                             "operationAmount": Decimal("0.20")},
                            {"operationDate": "2026-12-30T00:05:00Z", "typeOfOperation": "Debit",
                             "operationAmount": Decimal("0.50")}]},
        ]
        accounts = adapter.accounts(TODAY)
        self.assertEqual([row.number for row in accounts], [ACCOUNT])
        self.assertEqual(adapter.balances(accounts, TODAY)[0].balance, Decimal("21.30"))
        income = adapter.incomes(accounts, TODAY, TODAY)
        self.assertEqual((income[0].day, income[0].amount, income[0].count), (TODAY, Decimal("0.30"), 2))
        self.assertEqual(http.get.call_args.args[0], TBANK + "/sandbox/api/v1/statement")
        self.assertEqual(http.get.call_args.kwargs["params"]["cursor"], "page-two")
        self.assertEqual(http.get.call_args.kwargs["params"]["from"], "2026-12-29T21:00:00+00:00")
        http.get.side_effect = None
        http.get.return_value = {"operations": [], "nextCursor": "same"}
        with self.assertRaises(DataError):
            adapter.incomes(accounts, TODAY, TODAY)

    def test_sber_summaries_and_bank_generated_exports(self):
        http = Mock()
        http.get.side_effect = [
            {"accounts": [{"number": ACCOUNT, "currencyCode": "810", "openDate": TODAY.isoformat()}]},
            {"closingBalance": "22.13"},
            {"creditTurnover": "9.83", "creditTransactionsNumber": 1},
            {"id": "test-task"}, {"state": "EXECUTED", "url": "/v1/statement/download/test-file"},
            b"1CClientBankExchange\r\n",
            {"id": "another-task"}, {"state": "EXECUTED", "url": "/v1/statement/download/test-pdf"},
            b"%PDF-1.7\n",
        ]
        adapter = Sber(http, {ACCOUNT})
        accounts = adapter.accounts(TODAY)
        self.assertEqual(adapter.balances(accounts, TODAY)[0].balance, Decimal("22.13"))
        self.assertEqual(adapter.incomes(accounts, TODAY, TODAY)[0].amount, Decimal("9.83"))
        self.assertTrue(adapter.export(accounts, TODAY, TODAY, "1c").name.endswith(".txt"))
        self.assertTrue(adapter.export(accounts, TODAY, TODAY, "pdf").name.endswith(".pdf"))
        self.assertEqual(http.get.call_args.args[0], SBER + "/v1/statement/download/test-pdf")
        with self.assertRaises(DataError):
            sber_download("https://example.invalid/v1/statement/download/test-file")
        with self.assertRaises(DataError):
            sber_download("/v1/statement/download/test-file?query=1")

    def test_sber_period_limit_and_zip(self):
        from datetime import timedelta
        from financebot.core import Account
        adapter = Sber(Mock(), {ACCOUNT})
        items = [Account(ACCOUNT, "RUB")]
        with self.assertRaises(DataError):
            adapter.export(items, TODAY - timedelta(days=31), TODAY, "pdf")
        with patch.object(adapter, "bank_file", return_value=(b"%PDF-1.7", "pdf")):
            archive = adapter.export(items, TODAY - timedelta(days=1), TODAY, "pdf")
        with ZipFile(BytesIO(archive.data)) as zipped:
            self.assertEqual(len(zipped.namelist()), 2)
            self.assertIsNone(zipped.testzip())

    def test_alfa_only_sandbox_and_limited_first_page(self):
        http = Mock()
        http.get.side_effect = [
            {"accounts": [{"number": ACCOUNT, "currencyCode": "643", "amountBalance": "12.25"}]},
            {"transactions": [{"direction": "CREDIT", "amount": {"amount": 1}, "paymentPurpose": "Учебная оплата"}] * 16},
        ]
        adapter = Alfa(http, {ACCOUNT})
        accounts = adapter.accounts(TODAY)
        self.assertEqual(adapter.balances(accounts, TODAY)[0].balance, Decimal("12.25"))
        self.assertEqual(len(adapter.recent(accounts[0], TODAY)), 10)
        self.assertTrue(all(call.args[0].startswith(ALFA) for call in http.get.call_args_list))

    def test_http_checks_status_without_exposing_provider_response(self):
        with patch("financebot.banks.read_secret", return_value="placeholder"), \
             patch("financebot.banks.requests.Session") as session:
            response = session.return_value.__enter__.return_value.get.return_value.__enter__.return_value
            response.status_code = 403
            with self.assertRaisesRegex(DataError, "права"):
                BankHTTP("ignored").get(TBANK)
            response.iter_content.assert_not_called()
            self.assertFalse(session.return_value.__enter__.return_value.get.call_args.kwargs["allow_redirects"])


class TransportTest(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = load()
        settings.grants = {1: {"demo1": "exporter"}}
        self.bot = Bot(settings, lambda: TODAY)
        self.telegram = Telegram("0" * 5 + ":" + "x" * 20)
        self.addCleanup(self.telegram.close)
        self.telegram.api = Mock()

    def test_private_chat_and_cross_user_callbacks(self):
        base = {"from": {"id": 1}, "text": "/start"}
        for chat in [{"type": "group", "id": 1}, {"type": "private", "id": 2}]:
            self.telegram.update(self.bot, {"message": {**base, "chat": chat}})
        self.telegram.api.assert_not_called()
        self.telegram.update(self.bot, {"message": {**base, "chat": {"type": "private", "id": 1}}})
        data = self.telegram.api.call_args.args[1]
        self.assertTrue(data["protect_content"])
        self.assertEqual(data["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "org:demo1")
        call = {"id": "callback", "data": "file:demo1:demo:all:csv:week", "from": {"id": 2},
                "message": {"chat": {"id": 2, "type": "private"}}}
        self.telegram.update(self.bot, {"callback_query": call})
        self.assertIn("закрыт", self.telegram.api.call_args.args[1]["text"])
        call["from"]["id"] = call["message"]["chat"]["id"] = 1
        self.telegram.update(self.bot, {"callback_query": call})
        self.assertEqual(self.telegram.api.call_args.args[0], "sendDocument")
        self.assertEqual(self.telegram.api.call_args.args[1]["protect_content"], "true")

    def test_optional_openai_only_receives_predefined_help_prompt(self):
        with patch("financebot.help.read_secret", return_value="placeholder"), \
             patch("financebot.help.requests.Session") as session:
            post = session.return_value.__enter__.return_value.post
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"output": [{"type": "message",
                                                              "content": [{"type": "output_text", "text": "Справка"}]}]}
            self.assertIn("OpenAI", explanation("fake-file", "chosen-model"))
            self.assertEqual(post.call_args.kwargs["json"]["input"], PROMPT)
            self.assertIs(post.call_args.kwargs["json"]["store"], False)
            post.return_value.status_code = 429
            self.assertEqual(explanation("fake-file", "chosen-model"), HELP)


if __name__ == "__main__":
    unittest.main()
