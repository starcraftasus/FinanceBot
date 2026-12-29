from datetime import timedelta
from decimal import Decimal

from .core import Account, Transaction, activity
from .exports import report


class Demo:
    label = "Демо-банк"
    formats = ("pdf", "csv")

    def __init__(self, number):
        self.number = number

    def accounts(self, today):
        return [
            Account(f"DEMO-{self.number}-A", "RUB", Decimal(32000 + self.number * 7500) + Decimal("0.35")),
            Account(f"DEMO-{self.number}-B", "EUR", Decimal(900 + self.number * 30) + Decimal("0.20")),
        ]

    def balances(self, accounts, today):
        return accounts

    def transactions(self, account, start, end):
        # Invented weekly events generated relative to the selected report date.
        for offset in range(0, (end - start).days + 1):
            day = end - timedelta(days=offset)
            if day.weekday() not in (0, 2, 4) and offset:
                continue
            unit = account.currency
            base = self.number * (1500 if unit == "RUB" else 15)
            yield Transaction(day, unit, True, Decimal(base) + Decimal("0.25"),
                              "Студия Мятный Маяк", "Демонстрационная оплата услуг")
            yield Transaction(day, unit, False, Decimal(base // 2) + Decimal("0.10"),
                              "Мастерская Картонная Орбита", "Демонстрационная закупка")

    def incomes(self, accounts, start, end):
        return [row for account in accounts
                for row in activity(self.transactions(account, start, end), account, start, end)]

    def export(self, accounts, start, end, fmt):
        rows = [(account, row) for account in accounts for row in self.transactions(account, start, end)]
        return report(rows, start, end, fmt, "ДЕМО · синтетические данные")
