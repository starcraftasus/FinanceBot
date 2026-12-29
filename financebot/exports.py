import csv
from io import BytesIO, StringIO
import textwrap

import cairocffi as cairo

from .core import Document, money, sums

FORMATS = {"pdf": "PDF", "csv": "CSV", "1c": "1С"}


def cell(value):
    text = " ".join(str(value).split())
    # Preserve text cells as text in spreadsheet applications.
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def report(rows, start, end, fmt, label):
    if fmt == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output, delimiter=";")
        writer.writerow(["Дата", "Счёт", "Валюта", "Контрагент", "Назначение", "Приход", "Расход"])
        for account, row in rows:
            writer.writerow([row.day, cell(account.number[-4:]), row.currency, cell(row.party),
                             cell(row.purpose), row.amount if row.credit else "",
                             "" if row.credit else row.amount])
        return Document("transactions.csv", output.getvalue().encode("utf-8-sig"))
    output = BytesIO()
    surface = cairo.PDFSurface(output, 595.28, 841.89)
    context = cairo.Context(surface)
    context.select_font_face("DejaVu Sans")
    context.set_font_size(10)
    y = 44

    def line(value):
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
                    y = 44
                context.move_to(40, y)
                context.show_text(part[:end])
                y += 14
                part = part[end:].lstrip()

    line("Отчёт по операциям · " + label)
    line(f"{start:%d.%m.%Y} — {end:%d.%m.%Y}")
    for credit, heading in ((True, "Поступления"), (False, "Расходы")):
        totals = sums((row.currency, row.amount) for _, row in rows if row.credit == credit)
        line(heading + " · " + (", ".join(f"{money(value)} {unit}" for unit, value in totals.items()) or "—"))
    for account, row in rows:
        sign = "+" if row.credit else "−"
        line(f"{row.day:%d.%m.%Y} · ••••{account.number[-4:]} · {sign}{money(row.amount)} {row.currency}")
        line(f"{row.party[:240]} · {row.purpose[:500]}")
    surface.finish()
    return Document("transactions.pdf", output.getvalue())
