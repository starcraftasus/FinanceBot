"""Проверки FinanceBot без внешних API."""

import csv
import os
import unittest
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from unittest.mock import patch
from zipfile import ZipFile

from defusedxml import ElementTree

from financebot.bot import Bot
from financebot.core import DataError
from financebot.demo import HISTORY_DAYS, MARK, cashflow, summary
from financebot.demo_documents import export
from financebot.settings import load
from tests import present

END = date(2026, 12, 30)
START = END - timedelta(days=HISTORY_DAYS - 1)


class DemoFinanceTest(unittest.TestCase):
    """Проверки согласованности операций, аналитики и выгрузок."""

    def setUp(self) -> None:
        """Подготовить разрешения и фиксированную дату для тестов."""
        with patch.dict(os.environ, {}, clear=True):
            settings = load()
        settings.grants[1] = dict.fromkeys(settings.organizations, "exporter")
        self.bot = Bot(settings, lambda: END)
        self.demo = present(self.bot.demo)
        self.ws = present(self.demo.workspace(1))
        self.books = self.demo.books(self.ws, ("all", "all", "all"))

    def test_all_ledgers_and_summary_reconcile(self) -> None:
        """Сверить остатки, поступления и расходы по всем счетам."""
        self.assertEqual(len(self.books), 24)
        self.assertEqual(
            len({(book.organization, book.bank) for book in self.books}), 12
        )
        self.assertEqual(len({book.ledger.number for book in self.books}), 24)
        for book in self.books:
            with self.subTest(account=book.ledger.label):
                rows = list(book.ledger.transactions(START, END))
                self.assertGreater((rows[-1].day - rows[0].day).days, 90)
                self.assertTrue(any(row.credit for row in rows))
                self.assertTrue(any(not row.credit for row in rows))
                day = START + timedelta(days=92)
                self.assertEqual(
                    list(book.ledger.transactions(day, END)),
                    [row for row in rows if row.day >= day],
                )
                flow = cashflow(book, iter(rows), START, END)
                self.assertEqual(
                    flow.opening + flow.incoming - flow.outgoing, flow.closing
                )
                self.assertGreater(flow.outgoing, 0)
        totals = summary(self.books, START, END)
        for unit, flow in totals.items():
            individual = [
                summary(
                    self.demo.books(self.ws, (slug, "all", "all")), START, END
                )
                for slug in self.ws.organizations
            ]
            self.assertEqual(
                flow.closing, sum(group[unit].closing for group in individual)
            )
            self.assertEqual(
                flow.opening + flow.incoming - flow.outgoing, flow.closing
            )

    def test_csv_totals_and_operation_details(self) -> None:
        """Сверить строки операций с оборотами по счетам в CSV."""
        content = export(
            self.books, END - timedelta(days=6), END, "csv"
        ).data.decode("utf-8-sig")
        entries = list(csv.DictReader(StringIO(content), delimiter=";"))
        totals = {
            row["Счёт"]: row
            for row in entries
            if row["Тип"] == "Итог по счёту"
        }
        self.assertEqual(len(totals), 24)
        for account, total in totals.items():
            rows = [
                row
                for row in entries
                if row["Тип"] == "Операция" and row["Счёт"] == account
            ]
            self.assertEqual(
                sum(Decimal(row["Расход"] or 0) for row in rows),
                Decimal(total["Расход"]),
            )
            self.assertEqual(
                sum(Decimal(row["Приход"] or 0) for row in rows),
                Decimal(total["Приход"]),
            )
            self.assertTrue(
                all(
                    row["Статус"] == MARK
                    and row["Контрагент"]
                    and row["Назначение"]
                    for row in rows
                )
            )

    def test_xlsx_contains_typed_data_and_cyrillic_banner(self) -> None:
        """Проверить структуру XLSX, числа и кириллическую пометку."""
        document = export(self.books, END - timedelta(days=6), END, "xlsx")
        ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        with ZipFile(BytesIO(document.data)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn(
                MARK, archive.read("xl/sharedStrings.xml").decode("utf-8")
            )
            book = ElementTree.fromstring(archive.read("xl/workbook.xml"))
            self.assertEqual(
                [node.get("name") for node in book.findall(".//s:sheet", ns)],
                ["Остатки и обороты", "Операции"],
            )
            sheet = ElementTree.fromstring(
                archive.read("xl/worksheets/sheet1.xml")
            )
            self.assertEqual(len(sheet.findall(".//s:row", ns)), 26)
            self.assertNotEqual(
                present(sheet.find(".//s:c[@r='I3']", ns)).get("t"), "s"
            )

    def test_1c_cp1251_account_sections_match_ledger(self) -> None:
        """Сверить секции TXT и суммы рублёвых операций."""
        document = export(self.books, START, END, "1c")
        raw = document.data.decode("cp1251")
        self.assertTrue(
            raw.startswith("1CClientBankExchange\r\nВерсияФормата=1.03")
        )
        self.assertTrue(raw.endswith("КонецФайла\r\n"))
        self.assertIn(f"Отправитель={MARK}", raw)
        self.assertEqual(raw.count("СекцияРасчСчет\r\n"), 12)
        self.assertEqual(
            raw.count("СекцияДокумент="),
            raw.count(f"НазначениеПлатежа={MARK}"),
        )
        for book in self.books:
            if book.ledger.unit != "RUB":
                self.assertNotIn(f"РасчСчет={book.ledger.number}", raw)
                continue
            flow = cashflow(
                book, book.ledger.transactions(START, END), START, END
            )
            expected = (
                f"РасчСчет={book.ledger.number}\r\nНачальныйОстаток={flow.opening:.2f}"
                f"\r\nВсегоПоступило={flow.incoming:.2f}\r\nВсегоСписано={flow.outgoing:.2f}"
                f"\r\nКонечныйОстаток={flow.closing:.2f}"
            )
            self.assertIn(expected, raw)
        with self.assertRaises(DataError):
            export(
                [book for book in self.books if book.ledger.unit == "USD"],
                START,
                END,
                "1c",
            )

    def test_period_and_scope_navigation(self) -> None:
        """Пройти меню областей выгрузки и периодов анализа."""
        flows = (
            ("home", "Сравнить организации", "Этот месяц", "ООО «Тест 3»"),
            ("home", "📊 Общая аналитика", "Сегодня", "Движение денег"),
            (
                "org:demo2",
                "📊 Аналитика организации",
                "Эта неделя",
                "ООО «Тест 2»",
            ),
            (
                "bank:demo4:alfa",
                "📊 Аналитика банка",
                "Последние 90 дней",
                "Альфа-Бизнес",
            ),
        )
        for begin, section, period, expected in flows:
            start = self.bot.route(1, begin)
            middle = self.bot.route(1, dict(start.buttons)[section])
            result = self.bot.route(1, dict(middle.buttons)[period])
            self.assertIn(expected, result.text)
            self.assertTrue(
                all(len(action.encode()) <= 64 for _, action in result.buttons)
            )
            self.assertIn(
                "Период", self.bot.route(1, result.buttons[0][1]).text
            )
        for slug in self.ws.organizations:
            for code in self.ws.organizations[slug].banks:
                bank = self.bot.route(1, f"bank:{slug}:{code}")
                for label in ("💳 Счета и остатки", "Последние операции"):
                    self.assertIn(
                        label.removeprefix("💳 "),
                        self.bot.route(1, dict(bank.buttons)[label]).text,
                    )
                accounts = self.bot.route(
                    1, dict(bank.buttons)["📄 Документы банка"]
                )
                forex = self.bot.route(1, accounts.buttons[1][1])
                self.assertNotIn("TXT для 1С · RUB", dict(forex.buttons))
                self.assertIn("PDF", dict(forex.buttons))


if __name__ == "__main__":
    unittest.main()
