from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

PERIODS = {
    "day": "Сегодня",
    "yesterday": "Вчера",
    "week": "Текущая неделя",
    "month": "Текущий месяц",
    "year": "Текущий год",
}
CURRENCIES = {"643": "RUB", "810": "RUB", "840": "USD", "978": "EUR", "156": "CNY"}


class DataError(Exception):
    """The data source could not provide a complete result."""


def amount(value):
    if isinstance(value, dict):
        value = next(value[key] for key in ("amount", "value", "sum", "balance") if key in value)
    parsed = Decimal(str(value).replace(" ", "").replace(",", "."))
    if not parsed.is_finite() or abs(parsed) >= Decimal("1e24"):
        raise ValueError("Invalid money amount")
    return parsed


def currency(value):
    code = str(value).strip().upper()
    if not (code.isascii() and len(code) == 3 and (code.isalpha() or code.isdigit())):
        raise ValueError("Invalid currency")
    return CURRENCIES.get(code, code)


def bounds(period, today):
    if period == "yesterday":
        day = today - timedelta(days=1)
        return day, day
    starts = {
        "day": today,
        "week": today - timedelta(days=today.weekday()),
        "month": today.replace(day=1),
        "year": today.replace(month=1, day=1),
    }
    return starts[period], today


def days(start, end):
    return (start + timedelta(days=index) for index in range((end - start).days + 1))


@dataclass(frozen=True)
class Account:
    number: str
    currency: str
    balance: Decimal | None = None
    opened: date = date.min
    closed: date = date.max

    def active(self, day):
        return self.opened <= day <= self.closed


@dataclass(frozen=True)
class Transaction:
    day: date
    currency: str
    credit: bool
    amount: Decimal
    party: str
    purpose: str


@dataclass(frozen=True)
class Income:
    account: Account
    day: date
    amount: Decimal
    count: int


@dataclass(frozen=True)
class Document:
    name: str
    data: bytes


def sums(rows):
    totals = {}
    for unit, value in rows:
        totals[unit] = totals.get(unit, Decimal(0)) + value
    return totals


def money(value):
    return f"{value:,.2f}".replace(",", " ")


def activity(transactions, account, start, end):
    totals = {}
    for row in transactions:
        if row.credit and start <= row.day <= end:
            total, count = totals.get(row.day, (Decimal(0), 0))
            totals[row.day] = total + row.amount, count + 1
    return [Income(account, day, *totals[day]) for day in sorted(totals)]
