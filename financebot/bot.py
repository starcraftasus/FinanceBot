"""Маршрутизация Telegram-команд и меню подключений."""

import logging
import re
import secrets
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import blake2s

from .banks import Alfa, BankAdapter, Sber, TBank
from .core import PERIODS, Account, DataError, bounds, sums
from .demo import Demo
from .demo_ui import DemoUI
from .exports import FORMATS
from .help import explanation
from .screen import Buttons, Screen
from .screen import display_money as money
from .settings import Settings

ERROR = (
    "Не удалось получить полный результат. "
    "Проверьте подключение или повторите позже."
)


def account_label(account: Account) -> str:
    """Отобразить валюту и последние цифры счёта."""
    return f"••••{account.number[-4:]} · {account.currency}"


def totals_text(values: Iterable[tuple[str, Decimal]]) -> str:
    """Подготовить текст итогов по каждой валюте."""
    totals = sums(values)
    return (
        "\n".join(f"{money(value)} {unit}" for unit, value in totals.items())
        or "—"
    )


def chunk_lines(text: str, limit: int = 3800) -> Iterator[str]:
    """Разбить ответ на сообщения с учётом ограничения Telegram."""
    if limit <= 0:
        raise ValueError("Message length limit must be positive")
    while len(text) > limit:
        end = text.rfind("\n", 0, limit + 1)
        if end > 0:
            yield text[:end]
            text = text[end + 1 :]
        else:
            yield text[:limit]
            text = text[limit:]
    if text:
        yield text


class Bot:
    """Маршрутизатор команд с проверкой доступа к банковским данным."""

    def __init__(
        self, settings: Settings, clock: Callable[[], date] | None = None
    ) -> None:
        """Настроить маршрутизацию, дату и ключ кнопок выбора счёта."""
        self.settings = settings
        self.button_key = secrets.token_bytes(32)
        self.clock = clock or (lambda: datetime.now(settings.zone).date())
        self.demo = DemoUI(settings, self.clock) if settings.demo else None

    def text(self, user: int, text: str) -> Screen | None:
        """Передать текст в активный диалог демо."""
        return self.demo.text(user, text) if self.demo else None

    def route(self, user: int, action: str) -> Screen:
        """Проверить разрешения и обработать действие.

        В рабочем режиме путь кнопки указывает организацию и банк.
        Ошибки внешних данных превращаются в сообщения без содержимого
        банковского ответа. Демо использует отдельный маршрутизатор.
        """
        if self.demo:
            return self.demo.route(user, action)
        roles = self.settings.grants.get(user, {})
        if not roles:
            return Screen("Доступ закрыт. Обратитесь к администратору.")
        if action == "home":
            organizations = self.settings.organizations
            organizations = self.settings.organizations
            return Screen(
                "FinanceBot\n\nВыберите организацию",
                tuple(
                    (organization.name, f"org:{slug}")
                    for slug, organization in organizations.items()
                    if slug in roles
                )
                + (("Справка по FinanceBot", "help"),),
            )
        if action == "help":
            return Screen(
                explanation(
                    self.settings.openai_file, self.settings.openai_model
                ),
                (("‹ К организациям", "home"),),
            )
        parts = action.split(":")
        if len(parts) < 2 or parts[1] not in roles:
            return Screen(
                "Действие недоступно.", (("‹ К организациям", "home"),)
            )
        operation, slug = parts[:2]
        organization = self.settings.organizations[slug]
        if operation == "org" and len(parts) == 2:
            return Screen(
                organization.name + "\n\nВыберите банк",
                tuple(
                    (bank.label, f"bank:{slug}:{code}")
                    for code, bank in organization.banks.items()
                )
                + (("‹ К организациям", "home"),),
            )
        if len(parts) < 3 or parts[2] not in organization.banks:
            return Screen(
                "Действие недоступно.", (("‹ К организациям", "home"),)
            )
        code = parts[2]
        provider = organization.banks[code]
        if isinstance(provider, Demo):
            return Screen(ERROR)
        target = f"{slug}:{code}"
        back = (("‹ К разделам банка", f"bank:{target}"),)
        header = f"{organization.name} · {provider.label}\n"
        exporter = roles[slug] == "exporter"
        try:
            return self.bank_screen(
                operation, parts[3:], provider, target, header, back, exporter
            )
        except DataError as error:
            return Screen(header + "\n" + str(error), back)
        except (
            KeyError,
            ValueError,
            TypeError,
            InvalidOperation,
            OSError,
            StopIteration,
            OverflowError,
        ):
            logging.warning("Bank action did not return valid data")
            return Screen(header + "\n" + ERROR, back)

    def account_key(self, target: str, account: Account) -> str:
        """Получить ключ кнопки без полного номера счёта."""
        value = f"{target}:{account.number}".encode()
        return blake2s(value, key=self.button_key, digest_size=5).hexdigest()

    def bank_screen(
        self,
        operation: str,
        args: list[str],
        provider: BankAdapter,
        target: str,
        header: str,
        back: Buttons,
        exporter: bool,
    ) -> Screen:
        """Открыть пункт меню банка или сформировать ответ по счёту."""
        if operation == "bank" and not args:
            rows = [("💳 Баланс", f"balance:{target}")]
            if isinstance(provider, Alfa):
                rows.append(("Операции за сегодня", f"recent:{target}"))
            else:
                rows.append(("Поступления за неделю", f"incomes:{target}"))
            if exporter and provider.formats:
                rows.append(("📄 Скачать выписку", f"account:{target}"))
            rows.append(("‹ К банкам", "org:" + target.split(":")[0]))
            subtitle = (
                "Песочница Альфа-Банка\n\n"
                if isinstance(provider, Alfa)
                else "\n"
            )
            return Screen(header + subtitle + "Выберите раздел", tuple(rows))

        if operation == "balance" and not args:
            return self.balance_screen(provider, header, back)
        if (
            operation == "incomes"
            and not args
            and not isinstance(provider, Alfa)
        ):
            return self.income_screen(provider, header, back)
        if operation == "recent" and not args and isinstance(provider, Alfa):
            accounts = checked_accounts(provider, self.clock())
            buttons = tuple(
                (
                    account_label(account),
                    f"activity:{target}:{self.account_key(target, account)}",
                )
                for account in accounts
            )
            return Screen(header + "\nВыберите счёт", buttons + back)

        if (
            operation == "activity"
            and len(args) == 1
            and isinstance(provider, Alfa)
        ):
            today = self.clock()
            account = self.select(
                checked_accounts(provider, today),
                target,
                args[0],
                allow_all=False,
            )[0]
            recent = provider.recent(account, today)
            text = "\n\n".join(
                f"{direction} · {money(value)} "
                f"{account.currency}\n{purpose[:240]}"
                for direction, value, purpose in recent
            )
            return Screen(
                header
                + f"\n{account_label(account)}\nОперации · {today:%d.%m.%Y}\n"
                + "До десяти операций с первой страницы\n\n"
                + (text or "Операций нет."),
                back,
            )

        if not exporter or not provider.formats:
            return Screen("Действие недоступно.", back)
        if operation == "account" and not args:
            accounts = checked_accounts(provider, self.clock())
            buttons = tuple(
                (
                    account_label(a),
                    f"fmt:{target}:{self.account_key(target, a)}",
                )
                for a in accounts
            )
            return Screen(
                header + "\nВыберите счёт",
                buttons + (("Все счета", f"fmt:{target}:all"),) + back,
            )
        if operation == "fmt" and len(args) == 1:
            selected = args[0]
            if selected != "all" and not re.fullmatch(
                r"[a-f0-9]{10}", selected
            ):
                return Screen("Действие недоступно.", back)
            return Screen(
                header + "\nВыберите формат",
                tuple(
                    (FORMATS[fmt], f"period:{target}:{selected}:{fmt}")
                    for fmt in provider.formats
                )
                + (("‹ К счетам", f"account:{target}"),),
            )
        if (
            operation == "period"
            and len(args) == 2
            and args[1] in provider.formats
        ):
            selected, fmt = args
            if selected != "all" and not re.fullmatch(
                r"[a-f0-9]{10}", selected
            ):
                return Screen("Действие недоступно.", back)
            return Screen(
                header + "\nВыберите период",
                tuple(
                    (label, f"file:{target}:{selected}:{fmt}:{period}")
                    for period, label in PERIODS.items()
                )
                + (("‹ К форматам", f"fmt:{target}:{selected}"),),
            )
        if (
            operation == "file"
            and len(args) == 3
            and args[1] in provider.formats
            and args[2] in PERIODS
        ):
            selected, fmt, period = args
            today = self.clock()
            accounts = self.select(
                checked_accounts(provider, today), target, selected
            )
            start, end = bounds(period, today)
            return Screen(
                header + f"\n{start:%d.%m.%Y} — {end:%d.%m.%Y}",
                back,
                provider.export(accounts, start, end, fmt),
            )
        return Screen("Действие недоступно.", back)

    def balance_screen(
        self, provider: BankAdapter, header: str, back: Buttons
    ) -> Screen:
        """Показать остатки по счетам и итоги по валютам."""
        today = self.clock()
        accounts = checked_accounts(provider, today)
        balances = []
        for account in provider.balances(accounts, today):
            if account.balance is None:
                raise DataError("Банк не вернул остаток по счёту.")
            balances.append((account, account.balance))
        details = "\n".join(
            f"{account_label(account)} · {money(balance)}"
            for account, balance in balances
        )
        totals = totals_text(
            (account.currency, balance) for account, balance in balances
        )
        return Screen(
            header
            + f"\nБаланс · {today:%d.%m.%Y}\n{details}\n\nИтого\n{totals}",
            back,
        )

    def income_screen(
        self, provider: TBank | Sber, header: str, back: Buttons
    ) -> Screen:
        """Показать дневные поступления по счетам за текущую неделю."""
        today = self.clock()
        accounts = checked_accounts(provider, today)
        start, end = bounds("week", today)
        incomes = provider.incomes(accounts, start, end)
        details = "\n".join(
            f"{row.day:%d.%m} · {account_label(account)} "
            f"· {money(row.amount)} ({row.count} оп.)"
            for account in accounts
            for row in incomes
            if row.account == account
        )
        total = totals_text(
            (row.account.currency, row.amount) for row in incomes
        )
        text = details or "За период поступлений нет."
        return Screen(
            header + f"\nПоступления за неделю\n{start:%d.%m.%Y} "
            f"— {end:%d.%m.%Y}\n\n{text}\n\nИтого\n{total}",
            back,
        )

    def select(
        self,
        accounts: list[Account],
        target: str,
        key: str,
        allow_all: bool = True,
    ) -> list[Account]:
        """Вернуть выбранный счёт из актуального списка банка.

        Когда передан ключ all и выбор всех счетов разрешён, возвращает
        исходный список. Иначе неоднозначный или устаревший ключ
        вызывает DataError.
        """
        if allow_all and key == "all":
            return accounts
        matching = [
            account
            for account in accounts
            if self.account_key(target, account) == key
        ]
        if len(matching) == 1:
            return matching
        raise DataError("Счёт недоступен. Откройте меню заново.")


def checked_accounts(provider: BankAdapter, today: date) -> list[Account]:
    """Проверить, что список счетов непустой и номера уникальны."""
    accounts = sorted(
        provider.accounts(today), key=lambda account: account.number
    )
    if not accounts:
        raise DataError(
            "Нет доступных счетов. Проверьте настройки подключения."
        )
    if len(accounts) > 12 or len(
        {account.number for account in accounts}
    ) != len(accounts):
        raise DataError("Банк вернул некорректный список счетов.")
    return accounts
