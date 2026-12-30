"""Регрессии на границах CLI, Telegram и банковских данных."""

import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from financebot.__main__ import main
from financebot.banks import TBANK, Alfa, BankHTTP, Sber, TBank, sber_download
from financebot.bot import Bot, chunk_lines
from financebot.core import DataError
from financebot.settings import load
from financebot.telegram import Telegram
from tests import present

DAY = date(2026, 12, 30)
ACCOUNT = "0" * 19 + "1"


class CliTest(unittest.TestCase):
    """Проверки локального запуска и записи защищённого отчёта."""

    def setUp(self) -> None:
        """Очистить настройки окружения на время выполнения теста."""
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        stop_signal = patch("financebot.__main__.signal.signal")
        stop_signal.start()
        self.addCleanup(stop_signal.stop)

    def invoke(self, *args: str) -> str:
        """Запустить CLI с тестовыми аргументами и вернуть его вывод."""
        output = StringIO()
        with patch("sys.argv", ["financebot", *args]), redirect_stdout(output):
            main()
        return output.getvalue()

    def test_demo_outputs_bank_menus(self) -> None:
        """Проверить автономный запуск с фиксированной датой."""
        output = self.invoke("demo", "--date", DAY.isoformat())
        self.assertIn("ООО «Тест 1»", output)
        self.assertIn("СберБизнес", output)
        self.assertIn(DAY.strftime("%d.%m.%Y"), output)

    def test_export_writes_private_file_and_refuses_overwrite(self) -> None:
        """Записать отчёт с правами 0600 и сохранить его при повторе."""
        with TemporaryDirectory() as directory:
            output = Path(directory) / "demo.csv"
            args = [
                "demo-export",
                "--date",
                DAY.isoformat(),
                "--format",
                "csv",
                "--output",
                str(output),
                "--start",
                "2026-12-01",
                "--end",
                "2026-12-15",
            ]
            self.invoke(*args)
            before = output.read_bytes()
            self.assertIn("ДЕМО".encode(), before)
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                self.invoke(*args)
            self.assertEqual(output.read_bytes(), before)

    def test_export_rejects_partial_interval(self) -> None:
        """Отклонить произвольный период без обеих границ."""
        with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
            self.invoke(
                "demo-export",
                "--format",
                "pdf",
                "--output",
                "unused.pdf",
                "--start",
                DAY.isoformat(),
            )


class BankBoundaryTest(unittest.TestCase):
    """Проверки повреждённых банковских данных и реестра адаптеров."""

    def test_incomplete_amount_does_not_break_menu(self) -> None:
        """Показать штатное сообщение при сумме без значения."""
        with TemporaryDirectory() as directory:
            config = Path(directory) / "settings.json"
            config.write_text(
                json.dumps(
                    {
                        "organizations": {
                            "example": {
                                "name": "Учебная организация",
                                "banks": {
                                    "main": {
                                        "kind": "tbank",
                                        "token_file": str(
                                            config.with_suffix(".token")
                                        ),
                                        "accounts": [ACCOUNT],
                                    },
                                },
                            },
                        },
                        "access": {"1": {"example": "exporter"}},
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {"FINANCEBOT_MODE": "live", "FINANCEBOT_CONFIG": str(config)},
                clear=True,
            ):
                settings = load()
        bot = Bot(settings, lambda: DAY)
        self.assertIn("Т-Бизнес", dict(bot.route(1, "org:example").buttons))
        account = {"accountNumber": ACCOUNT, "currency": "643", "balance": 5}
        with patch.object(
            BankHTTP,
            "get",
            side_effect=[
                [account],
                {
                    "operations": [
                        {
                            "typeOfOperation": "Credit",
                            "operationDate": "2026-12-30T12:00:00Z",
                            "operationAmount": {},
                        }
                    ],
                },
            ],
        ):
            response = bot.route(1, "file:example:main:all:pdf:week")
        self.assertIsNone(response.document)
        self.assertIn("Не удалось получить полный результат", response.text)

    def test_transport_uses_tls_and_decodes_decimal(self) -> None:
        """Сверить параметры HTTPS и точность банковской суммы."""
        with (
            patch("financebot.banks.read_secret", return_value="placeholder"),
            patch("financebot.banks.requests.Session") as session,
        ):
            client = session.return_value.__enter__.return_value
            response = client.get.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_content.return_value = [b'{"amount": 0.02}']
            http = BankHTTP("unused.path")
            result = http.get(TBANK)
            self.assertEqual(result["amount"], Decimal("0.02"))
            self.assertIs(client.get.call_args.kwargs["verify"], True)
            self.assertIs(
                client.get.call_args.kwargs["allow_redirects"], False
            )
            self.assertEqual(http.get(TBANK, binary=True), b'{"amount": 0.02}')
            response.iter_content.return_value = [b"invalid JSON"]
            with self.assertRaises(DataError):
                http.get(TBANK)

    def test_expired_request_never_opens_session(self) -> None:
        """Не начинать сетевой запрос при уже истёкшем сроке."""
        with patch("financebot.banks.requests.Session") as session:
            with self.assertRaisesRegex(DataError, "Истекло время"):
                BankHTTP("unused.path").get(TBANK, deadline=0)
            session.assert_not_called()

    def test_sber_rejects_dot_path_after_download_prefix(self) -> None:
        """Отклонить адрес, который меняет путь после нормализации."""
        for path in (".", ".."):
            with self.subTest(path=path), self.assertRaises(DataError):
                sber_download("/v1/statement/download/" + path)

    def test_factory_builds_mtls_only_with_ca_path(self) -> None:
        """Проверить адаптеры и обязательность файла CA."""
        from zoneinfo import ZoneInfo

        from financebot.banks import create_provider

        with TemporaryDirectory() as directory:
            config = {
                "accounts": [ACCOUNT],
                "token_file": str(Path(directory) / "bank.token"),
                "client_cert": "cert.pem",
                "client_key": "client.pem",
                "ca_bundle": "ca.pem",
            }
            zone = ZoneInfo("UTC")
            self.assertIsInstance(create_provider("sber", config, zone), Sber)
            self.assertIsInstance(create_provider("alfa", config, zone), Alfa)
            self.assertIsInstance(
                create_provider("tbank", config, zone), TBank
            )
            with self.assertRaises(ValueError):
                create_provider("alfa", {**config, "ca_bundle": False}, zone)


class TelegramBoundaryTest(unittest.TestCase):
    """Устойчивость транспорта при повреждённых обновлениях."""

    def setUp(self) -> None:
        """Настроить подставной API Telegram и учётную запись демо."""
        with patch.dict(os.environ, {}, clear=True):
            settings = load()
        settings.grants = {1: {"demo1": "exporter"}}
        self.bot = Bot(settings, lambda: DAY)
        self.telegram = Telegram("0" * 5 + ":" + "x" * 20)
        self.addCleanup(self.telegram.close)
        api_patch = patch.object(self.telegram, "api")
        self.api = api_patch.start()
        self.addCleanup(api_patch.stop)

    def test_ignores_updates_without_private_text_or_callback(self) -> None:
        """Пропустить события без полного личного сообщения."""
        chat = {"id": 1, "type": "private"}
        for update in (
            {"callback_query": {"message": None}},
            {"message": {"chat": chat, "from": {"id": 1}, "text": None}},
            {"message": {"chat": [], "from": {"id": 1}, "text": "/start"}},
            {"callback_query": "broken"},
        ):
            self.telegram.update(self.bot, update)
        self.api.assert_not_called()

    def test_export_menu_preserves_selected_currency_account(self) -> None:
        """Не подменять валютный счёт рублёвым в меню форматов."""
        screen = self.bot.route(1, "export:demo1:tbank:1")
        self.assertIn("EUR", screen.text)
        self.assertNotIn("TXT для 1С · RUB", dict(screen.buttons))
        self.assertEqual(
            dict(screen.buttons)["CSV"], "period:csv:demo1:tbank:1"
        )

    def test_long_lines_are_preserved(self) -> None:
        """Доставить продолжение строки вместо обрезания текста."""
        long_line = "т" * 4000 + "конец"
        chunks = list(chunk_lines(long_line))
        self.assertEqual("".join(chunks), long_line)
        self.assertTrue(all(len(chunk) <= 3800 for chunk in chunks))

    def test_poll_skips_bad_events_and_continues_after_bad_result(
        self,
    ) -> None:
        """Обновить смещение после восстановления опроса."""
        self.api.side_effect = [
            {},
            True,
            None,
            ["broken", {"update_id": "bad"}, {"update_id": 25}],
            KeyboardInterrupt(),
        ]
        with (
            patch("financebot.telegram.time.sleep"),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.telegram.poll(self.bot)
        self.assertEqual(self.api.call_args.args[1]["offset"], 26)


class LiveRouteTest(unittest.TestCase):
    """Рабочие ветви интерфейса с подставным банковским HTTP."""

    def test_tbank_csv_through_menu(self) -> None:
        """Получить CSV после выбора счёта, формата и периода."""
        from zoneinfo import ZoneInfo

        from financebot.settings import Organization

        with patch.dict(os.environ, {}, clear=True):
            settings = load()
        adapter = TBank(Mock(), {ACCOUNT}, ZoneInfo("UTC"))
        account = {"accountNumber": ACCOUNT, "currency": "643", "balance": 1}
        operation = {
            "operationDate": "2026-12-30T12:00:00Z",
            "typeOfOperation": "Debit",
            "operationAmount": "0.20",
            "payPurpose": "=1+1",
        }
        # Мок подменяет запросы, а не парсинг операций и экспорт.
        with patch.object(adapter.http, "get") as get:
            get.side_effect = [
                [account],
                [account],
                {"operations": [operation]},
            ]
            settings.demo = False
            settings.organizations = {
                "demo1": Organization("Учебная группа", {"main": adapter}),
            }
            settings.grants = {1: {"demo1": "exporter"}}
            bot = Bot(settings, lambda: DAY)
            accounts = bot.route(1, "account:demo1:main")
            formats = bot.route(1, accounts.buttons[0][1])
            periods = bot.route(1, dict(formats.buttons)["CSV"])
            screen = bot.route(1, dict(periods.buttons)["Сегодня"])
        text = present(screen.document).data.decode("utf-8-sig")
        self.assertIn("'=1+1", text)
        self.assertIn("0.20", text)


if __name__ == "__main__":
    unittest.main()
