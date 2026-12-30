"""Воспроизводимые синтетические операции и обороты."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cached_property
from itertools import accumulate

from .core import Transaction, days

BANK_NAMES = {
    "tbank": "Т-Бизнес",
    "sber": "СберБизнес",
    "alfa": "Альфа-Бизнес",
}
FX = {"tbank": "EUR", "sber": "CNY", "alfa": "USD"}
MARK = "ДЕМО — НЕ БАНКОВСКИЙ ДОКУМЕНТ"
HISTORY_DAYS = 180
EPOCH = date(2020, 1, 1)
PARTIES = (
    (
        "Студия Мятный Маяк",
        "Оплата эскизов для учебного каталога",
        "Мастерская Картонная Орбита",
        "Закупка макетных материалов",
    ),
    (
        "Бюро Бумажный Парус",
        "Оплата серии демонстрационных макетов",
        "Ателье Лунный Картон",
        "Оплата печати тестовых образцов",
    ),
    (
        "Лаборатория Плюшевый Компас",
        "Аванс за учебный проект",
        "Студия Черничный Фонарь",
        "Аренда декораций для макета",
    ),
)


def money_from_minor(value: int) -> Decimal:
    """Перевести целые копейки или центы в денежные единицы."""
    return Decimal(value).scaleb(-2)


@dataclass(frozen=True)
class Ledger:
    """Синтетический счёт с воспроизводимыми операциями."""

    seed: int
    unit: str

    @property
    def number(self) -> str:
        """Вернуть вымышленный номер счёта для демо."""
        # Ведущие нули отличают вымышленные реквизиты от настоящих.
        return f"{self.seed:020d}"

    @property
    def label(self) -> str:
        """Вернуть название для экрана выбора."""
        return (
            f"{'Расчётный' if self.unit == 'RUB' else 'Валютный'} "
            f"· ••••{self.number[-4:]} · {self.unit}"
        )

    @cached_property
    def schedule(self) -> list[tuple[int, int]]:
        """Сформировать цикл поступлений и списаний."""
        # Цикл длится 28 дней. Все суммы в копейках или центах.
        scale = 100 if self.unit == "RUB" else 1
        result = []
        for slot in range(28):
            base = (1350 + (self.seed * 13 + slot * 73) % 3100) * scale
            if (slot + self.seed) % 3 == 0:
                result.append((base + 25, base - (73 + slot) * scale))
            elif (slot + self.seed) % 7 == 0:
                result.append((0, (110 + slot) * scale))
            else:
                result.append((0, 0))
        return result

    @cached_property
    def net(self) -> tuple[int, ...]:
        """Рассчитать накопительный оборот с начала цикла."""
        return tuple(
            accumulate(
                (credit - debit for credit, debit in self.schedule), initial=0
            )
        )

    def balance(self, day: date) -> Decimal:
        """Рассчитать остаток на конец дня по синтетическому журналу."""
        cycles, slot = divmod((day - EPOCH).days + 1, len(self.schedule))
        scale = 100 if self.unit == "RUB" else 1
        opening = (92_000 + (self.seed * 71) % 310_000) * scale
        return money_from_minor(
            opening + cycles * self.net[-1] + self.net[slot]
        )

    def transactions(self, start: date, end: date) -> Iterator[Transaction]:
        """Сформировать операции за период включительно."""
        for day in days(start, end):
            slot = (day - EPOCH).days % len(self.schedule)
            credit, debit = self.schedule[slot]
            buyer, income, vendor, expense = PARTIES[
                (self.seed + slot) % len(PARTIES)
            ]
            if credit:
                yield Transaction(
                    day,
                    self.unit,
                    True,
                    money_from_minor(credit),
                    buyer,
                    income,
                )
            if debit:
                yield Transaction(
                    day,
                    self.unit,
                    False,
                    money_from_minor(debit),
                    vendor,
                    expense,
                )


@dataclass(frozen=True)
class Demo:
    """Демонстрационное банковское подключение с двумя счетами."""

    seed: int
    brand: str
    foreign_unit: str | None = None

    @property
    def label(self) -> str:
        """Вернуть название для экрана выбора."""
        return BANK_NAMES[self.brand]

    @property
    def accounts(self) -> tuple[Ledger, Ledger]:
        """Вернуть рублёвый и валютный счета этого подключения."""
        return (
            Ledger(self.seed * 2, "RUB"),
            Ledger(self.seed * 2 + 1, self.foreign_unit or FX[self.brand]),
        )


@dataclass(frozen=True)
class Book:
    """Синтетический счёт вместе с названиями организации и банка."""

    organization: str
    bank: str
    ledger: Ledger


@dataclass(frozen=True)
class Flow:
    """Начальный остаток, поступления, списания и конечный остаток."""

    opening: Decimal = Decimal(0)
    incoming: Decimal = Decimal(0)
    outgoing: Decimal = Decimal(0)
    closing: Decimal = Decimal(0)


def cashflow(
    book: Book, transactions: Iterable[Transaction], start: date, end: date
) -> Flow:
    """Свернуть операции счёта в остатки и обороты за период."""
    incoming = outgoing = Decimal(0)
    for row in transactions:
        if row.credit:
            incoming += row.amount
        else:
            outgoing += row.amount
    return Flow(
        book.ledger.balance(date.fromordinal(start.toordinal() - 1)),
        incoming,
        outgoing,
        book.ledger.balance(end),
    )


def summary(books: Iterable[Book], start: date, end: date) -> dict[str, Flow]:
    """Объединить обороты выбранных счетов отдельно по каждой валюте."""
    result: dict[str, Flow] = {}
    for book in books:
        unit = book.ledger.unit
        flow = cashflow(book, book.ledger.transactions(start, end), start, end)
        previous = result.get(unit, Flow())
        result[unit] = Flow(
            previous.opening + flow.opening,
            previous.incoming + flow.incoming,
            previous.outgoing + flow.outgoing,
            previous.closing + flow.closing,
        )
    return dict(sorted(result.items()))
