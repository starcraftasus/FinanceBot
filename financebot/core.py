"""Общие модели банковских данных и расчёты по календарным периодам."""

from collections.abc import Iterable, Iterator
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
CURRENCIES = {
    "643": "RUB",
    "810": "RUB",
    "840": "USD",
    "978": "EUR",
    "156": "CNY",
}


class DataError(Exception):
    """Ошибка получения данных, которую можно показать пользователю."""


def amount(value: object) -> Decimal:
    """Преобразовать банковскую сумму в конечное десятичное число.

    Поддерживает отдельное значение и объект со значением суммы.
    Объект без суммы и число вне допустимого диапазона отклоняются.
    """
    if isinstance(value, dict):
        for key in ("amount", "value", "sum", "balance"):
            if key in value:
                value = value[key]
                break
        else:
            raise ValueError("Money object has no amount field")
    parsed = Decimal(str(value).replace(" ", "").replace(",", "."))
    if not parsed.is_finite() or abs(parsed) >= Decimal("1e24"):
        raise ValueError("Invalid money amount")
    return parsed


def currency(value: object) -> str:
    """Проверить код валюты и нормализовать цифровую форму."""
    code = str(value).strip().upper()
    if not (
        code.isascii()
        and len(code) == 3
        and (code.isalpha() or code.isdigit())
    ):
        raise ValueError("Invalid currency")
    return CURRENCIES.get(code, code)


def bounds(period: str, today: date) -> tuple[date, date]:
    """Вернуть включительные границы календарного периода."""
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


def days(start: date, end: date) -> Iterator[date]:
    """Перебрать даты от начала до конца периода включительно."""
    return (
        start + timedelta(days=index)
        for index in range((end - start).days + 1)
    )


@dataclass(frozen=True)
class Account:
    """Банковский счёт с валютой и периодом активности."""

    number: str
    currency: str
    balance: Decimal | None = None
    opened: date = date.min
    closed: date = date.max

    def active(self, day: date) -> bool:
        """Проверить, входит ли дата в период активности счёта."""
        return self.opened <= day <= self.closed


@dataclass(frozen=True)
class Transaction:
    """Операция по счёту с реквизитами платежа."""

    day: date
    currency: str
    credit: bool
    amount: Decimal
    party: str
    purpose: str


@dataclass(frozen=True)
class Income:
    """Дневная сумма и количество входящих операций по счёту."""

    account: Account
    day: date
    amount: Decimal
    count: int


@dataclass(frozen=True)
class Document:
    """Готовый файл для отправки в Telegram или сохранения на диск."""

    name: str
    data: bytes


def sums(rows: Iterable[tuple[str, Decimal]]) -> dict[str, Decimal]:
    """Суммировать значения по ключам, без конвертации."""
    totals: dict[str, Decimal] = {}
    for unit, value in rows:
        totals[unit] = totals.get(unit, Decimal(0)) + value
    return totals


def money(value: Decimal) -> str:
    """Отформатировать сумму для отчёта с двумя знаками после точки."""
    return f"{value:,.2f}".replace(",", " ")


def activity(
    transactions: Iterable[Transaction],
    account: Account,
    start: date,
    end: date,
) -> list[Income]:
    """Сгруппировать поступления по дням периода."""
    totals: dict[date, tuple[Decimal, int]] = {}
    for row in transactions:
        if row.credit and start <= row.day <= end:
            total, count = totals.get(row.day, (Decimal(0), 0))
            totals[row.day] = total + row.amount, count + 1
    return [Income(account, day, *totals[day]) for day in sorted(totals)]
