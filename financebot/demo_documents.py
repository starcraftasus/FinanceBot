"""Выгрузки и графики исключительно по синтетическим данным демо."""

import csv
from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal
from io import BytesIO, StringIO

import cairocffi as cairo
import xlsxwriter

from .core import DataError, Document, Transaction, days
from .demo import MARK, PARTIES, Book, Flow, Ledger, cashflow
from .exports import cell, pdf_report
from .screen import display_money as money

Entry = tuple[Book, list[Transaction], Flow]
# Порядок типов соответствует столбцам COLUMNS.
TableRow = tuple[
    str,
    str,
    str,
    str,
    str,
    str | date,
    str,
    str,
    Decimal | None,
    Decimal | None,
    Decimal | None,
    Decimal | None,
    str,
]

FORMATS = {
    "pdf": "PDF",
    "csv": "CSV",
    "xlsx": "XLSX",
    "1c": "TXT для 1С · RUB",
}
COLUMNS = (
    "Тип",
    "Организация",
    "Банк",
    "Счёт",
    "Валюта",
    "Дата",
    "Контрагент",
    "Назначение",
    "Приход",
    "Расход",
    "Начальный остаток",
    "Конечный остаток",
    "Статус",
)


def export(
    books: Sequence[Book], start: date, end: date, fmt: str
) -> Document:
    """Сформировать демофайл с маркировкой и проверкой лимитов."""
    if fmt == "1c":
        books = [book for book in books if book.ledger.unit == "RUB"]
        if not books:
            raise DataError("Формат обмена с 1С доступен для рублёвых счетов.")
    if not books:
        raise DataError("В выбранном разделе нет счетов.")
    entries = []
    for book in books:
        transactions = list(book.ledger.transactions(start, end))
        entries.append(
            (book, transactions, cashflow(book, transactions, start, end))
        )
    if fmt == "1c":
        return Document(
            "financebot-demo-1c.txt", client_bank(entries, start, end)
        )
    if fmt == "pdf":
        if sum(len(transactions) for _, transactions, _ in entries) > 4000:
            raise DataError(
                "Для такого объёма выберите CSV "
                "или XLSX либо сократите период."
            )
        return Document(
            "financebot-demo.pdf",
            pdf_report(pdf_lines(entries, start, end), banner=MARK),
        )
    if fmt == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output, delimiter=";")
        writer.writerow(COLUMNS)
        writer.writerows(
            [cell(value) if isinstance(value, str) else value for value in row]
            for row in table_rows(entries, start, end)
        )
        return Document(
            "financebot-demo.csv", output.getvalue().encode("utf-8-sig")
        )
    if fmt == "xlsx":
        return Document("financebot-demo.xlsx", workbook(entries, start, end))
    raise ValueError("Unsupported demo document format")


def table_rows(
    entries: list[Entry], start: date, end: date
) -> Iterator[TableRow]:
    """Вывести строки сводки и операций для табличных форматов."""
    for book, transactions, flow in entries:
        account = (
            book.organization,
            book.bank,
            book.ledger.number,
            book.ledger.unit,
        )
        yield (
            "Итог по счёту",
            *account,
            f"{start:%d.%m.%Y} — {end:%d.%m.%Y}",
            "",
            "",
            flow.incoming,
            flow.outgoing,
            flow.opening,
            flow.closing,
            MARK,
        )
        for row in transactions:
            yield (
                "Операция",
                *account,
                row.day,
                row.party,
                row.purpose,
                row.amount if row.credit else None,
                row.amount if not row.credit else None,
                None,
                None,
                MARK,
            )


def workbook(entries: list[Entry], start: date, end: date) -> bytes:
    """Собрать XLSX с отдельными листами для итогов и операций."""
    output = BytesIO()
    with xlsxwriter.Workbook(
        output,
        {
            "in_memory": True,
            "strings_to_formulas": False,
            "strings_to_urls": False,
        },
    ) as book:
        banner = book.add_format(
            {"bold": True, "font_color": "#982d22", "bg_color": "#fbe8e2"}
        )
        header = book.add_format(
            {"bold": True, "font_color": "#ffffff", "bg_color": "#214238"}
        )
        decimal = book.add_format({"num_format": "#,##0.00"})
        date_format = book.add_format({"num_format": "dd.mm.yyyy"})
        sheets = {
            "Итог по счёту": book.add_worksheet("Остатки и обороты"),
            "Операция": book.add_worksheet("Операции"),
        }
        positions = dict.fromkeys(sheets, 2)
        for sheet in sheets.values():
            sheet.merge_range("A1:M1", MARK, banner)
            sheet.write_row(1, 0, COLUMNS, header)
            sheet.freeze_panes(2, 0)
            for column, width in enumerate(
                (16, 24, 21, 24, 10, 25, 30, 52, 15, 15, 18, 18, 36)
            ):
                sheet.set_column(column, column, width)
        for row in table_rows(entries, start, end):
            kind = row[0]
            sheet = sheets[kind]
            index = positions[kind]
            sheet.write_row(index, 0, row[:5])
            sheet.write(index, 5, row[5], date_format)
            sheet.write_row(index, 6, row[6:8])
            sheet.write_row(index, 8, row[8:12], decimal)
            sheet.write(index, 12, row[12])
            positions[kind] += 1
        for kind, sheet in sheets.items():
            sheet.autofilter(1, 0, positions[kind] - 1, len(COLUMNS) - 1)
    return output.getvalue()


def pdf_lines(entries: list[Entry], start: date, end: date) -> Iterator[str]:
    """Подготовить строки выписки по каждому синтетическому счёту."""
    yield f"Отчёт по операциям · {start:%d.%m.%Y} — {end:%d.%m.%Y}"
    for book, transactions, flow in entries:
        yield ""
        yield f"{book.organization} · {book.bank} · {book.ledger.label}"
        yield (
            f"На начало {money(flow.opening)} · На конец "
            f"{money(flow.closing)} {book.ledger.unit}"
        )
        yield (
            f"Поступления {money(flow.incoming)} · Расходы "
            f"{money(flow.outgoing)} {book.ledger.unit}"
        )
        for row in transactions:
            sign = "+" if row.credit else "−"
            yield (
                f"{row.day:%d.%m.%Y} · {sign}{money(row.amount)} "
                f"{row.currency} · {row.party}"
            )
            yield row.purpose


def client_bank(entries: list[Entry], start: date, end: date) -> bytes:
    """Сформировать учебный рублёвый TXT для обмена с 1С."""
    dates = [f"ДатаНачала={start:%d.%m.%Y}", f"ДатаКонца={end:%d.%m.%Y}"]
    lines = [
        "1CClientBankExchange",
        "ВерсияФормата=1.03",
        "Кодировка=Windows",
        f"Отправитель={MARK}",
        f"ДатаСоздания={end:%d.%m.%Y}",
        "ВремяСоздания=00:00:00",
        *dates,
        *(f"РасчСчет={book.ledger.number}" for book, _, _ in entries),
        "Документ=Платежное поручение",
    ]
    for book, _, flow in entries:
        lines.extend(
            [
                "СекцияРасчСчет",
                *dates,
                f"РасчСчет={book.ledger.number}",
                f"НачальныйОстаток={flow.opening:.2f}",
                f"ВсегоПоступило={flow.incoming:.2f}",
                f"ВсегоСписано={flow.outgoing:.2f}",
                f"КонечныйОстаток={flow.closing:.2f}",
                "КонецРасчСчет",
            ]
        )
    counter = 0
    party_names = [
        name for buyer, _, seller, _ in PARTIES for name in (buyer, seller)
    ]
    party_accounts = {
        name: f"{index:020d}" for index, name in enumerate(party_names, 90_000)
    }
    for book, transactions, _ in entries:
        for row in transactions:
            counter += 1
            owned = (book.organization, book.ledger.number)
            party = (row.party, party_accounts[row.party])
            payer, payee = (party, owned) if row.credit else (owned, party)
            posted = "ДатаПоступило" if row.credit else "ДатаСписано"
            lines.extend(
                [
                    "СекцияДокумент=Платежное поручение",
                    f"Номер={counter}",
                    f"Дата={row.day:%d.%m.%Y}",
                    f"{posted}={row.day:%d.%m.%Y}",
                    f"Сумма={row.amount:.2f}",
                    f"Плательщик={payer[0]}",
                    f"ПлательщикСчет={payer[1]}",
                    f"ПлательщикИНН={'0' * 10}",
                    f"ПлательщикБИК={'0' * 9}",
                    f"Получатель={payee[0]}",
                    f"ПолучательСчет={payee[1]}",
                    f"ПолучательИНН={'0' * 10}",
                    f"ПолучательБИК={'0' * 9}",
                    "ВидОплаты=01",
                    f"НазначениеПлатежа={MARK}. {row.purpose}",
                    "КонецДокумента",
                ]
            )
    return ("\r\n".join(lines + ["КонецФайла", ""])).encode("cp1251")


def chart(books: Sequence[Book], start: date, end: date) -> Document:
    """Сформировать PNG динамики дневных остатков по каждой валюте."""
    by_unit: dict[str, list[Ledger]] = {}
    for book in books:
        by_unit.setdefault(book.ledger.unit, []).append(book.ledger)
    width = 900
    height = 100 + 138 * len(by_unit)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(0.97, 0.98, 0.96)
    ctx.paint()
    ctx.select_font_face("DejaVu Sans")

    def text(x: float, y: float, value: str, size: int) -> None:
        """Подписать график в заданной точке холста."""
        ctx.set_source_rgb(0.08, 0.20, 0.16)
        ctx.set_font_size(size)
        ctx.move_to(x, y)
        ctx.show_text(value)

    text(32, 38, "Динамика остатков на конец дня", 24)
    text(32, 65, f"Демо · {start:%d.%m.%Y} — {end:%d.%m.%Y}", 16)
    for index, (unit, ledgers) in enumerate(sorted(by_unit.items())):
        values = [
            sum((ledger.balance(day) for ledger in ledgers), Decimal(0))
            for day in days(start, end)
        ]
        low, high = min(values), max(values)
        y = 102 + index * 138
        text(32, y, f"{unit} · от {money(low)} до {money(high)}", 16)
        ctx.set_source_rgb(0.80, 0.87, 0.82)
        ctx.rectangle(32, y + 15, 836, 83)
        ctx.fill()
        ctx.set_source_rgb(0.05, 0.40, 0.29)
        ctx.set_line_width(3)
        for offset, value in enumerate(values):
            x = 36 + 828 * offset / max(len(values) - 1, 1)
            plot_y = (
                y
                + 90
                - 65
                * (float((value - low) / (high - low)) if high != low else 0.5)
            )
            if offset == 0:
                ctx.move_to(x, plot_y)
                if len(values) == 1:
                    ctx.arc(x + 3, plot_y, 3, 0, 6.29)
            else:
                ctx.line_to(x, plot_y)
        ctx.stroke()
    output = BytesIO()
    surface.write_to_png(output)
    return Document("financebot-demo-dynamics.png", output.getvalue())
