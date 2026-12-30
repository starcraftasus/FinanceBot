"""Отчёты по операциям и общая разметка многостраничного PDF."""

import csv
import textwrap
from collections.abc import Iterable, Iterator, Sequence
from datetime import date
from io import BytesIO, StringIO

import cairocffi as cairo

from .core import Account, Document, Transaction, money, sums

FORMATS = {"pdf": "PDF", "csv": "CSV", "1c": "1С"}


def cell(value: object) -> str:
    """Экранировать текстовую ячейку CSV от выполнения формулы.

    Пробелы и переносы нормализуются до проверки первого символа,
    чтобы табличный редактор не интерпретировал текст как формулу.
    """
    text = " ".join(str(value).split())
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def report(
    rows: Sequence[tuple[Account, Transaction]],
    start: date,
    end: date,
    fmt: str,
    label: str,
) -> Document:
    """Сформировать отчёт по операциям в PDF или CSV."""
    if fmt == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output, delimiter=";")
        writer.writerow(
            [
                "Дата",
                "Счёт",
                "Валюта",
                "Контрагент",
                "Назначение",
                "Приход",
                "Расход",
            ]
        )
        for account, row in rows:
            writer.writerow(
                [
                    row.day,
                    cell(account.number[-4:]),
                    row.currency,
                    cell(row.party),
                    cell(row.purpose),
                    row.amount if row.credit else "",
                    "" if row.credit else row.amount,
                ]
            )
        return Document(
            "transactions.csv", output.getvalue().encode("utf-8-sig")
        )

    def lines() -> Iterator[str]:
        """Вывести заголовок, итоги по валютам и строки операций."""
        yield "Отчёт по операциям · " + label
        yield f"{start:%d.%m.%Y} — {end:%d.%m.%Y}"
        for credit, heading in ((True, "Поступления"), (False, "Расходы")):
            totals = sums(
                (row.currency, row.amount)
                for _, row in rows
                if row.credit == credit
            )
            yield (
                heading
                + " · "
                + (
                    ", ".join(
                        f"{money(value)} {unit}"
                        for unit, value in totals.items()
                    )
                    or "—"
                )
            )
        for account, row in rows:
            sign = "+" if row.credit else "−"
            yield (
                f"{row.day:%d.%m.%Y} · ••••{account.number[-4:]} "
                f"· {sign}{money(row.amount)} {row.currency}"
            )
            yield f"{row.party[:240]} · {row.purpose[:500]}"

    return Document("transactions.pdf", pdf_report(lines()))


def pdf_report(lines: Iterable[str], banner: str | None = None) -> bytes:
    """Сверстать PDF с переносами и пометкой на страницах."""
    output = BytesIO()
    surface = cairo.PDFSurface(output, 595.28, 841.89)
    context = cairo.Context(surface)
    context.select_font_face("DejaVu Sans")
    context.set_font_size(10)

    def page_header() -> int:
        """Нарисовать пометку и вернуть позицию текста."""
        if banner:
            context.set_source_rgb(0.52, 0.18, 0.13)
            context.move_to(40, 35)
            context.show_text(banner)
        context.set_source_rgb(0.1, 0.16, 0.14)
        return 58 if banner else 44

    y = page_header()

    def line(value: str) -> None:
        """Добавить строку с переносом текста и страниц."""
        nonlocal y
        value = " ".join(value.replace(chr(0), " ").split())
        for part in textwrap.wrap(value, width=82):
            while part:
                end = len(part)
                while context.text_extents(part[:end])[4] > 515:
                    end -= 1
                if end < len(part):
                    space = part.rfind(" ", 0, end + 1)
                    if space > 0:
                        end = space
                if y > 800:
                    context.show_page()
                    y = page_header()
                context.move_to(40, y)
                context.show_text(part[:end])
                y += 14
                part = part[end:].lstrip()

    for value in lines:
        if value:
            line(value)
        else:
            y += 14
    surface.finish()
    return output.getvalue()
