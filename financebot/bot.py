from datetime import datetime
from decimal import InvalidOperation
from hashlib import blake2s
import logging
import re
import secrets

from .banks import Alfa
from .core import DataError, PERIODS, bounds, sums
from .demo_ui import DemoUI
from .exports import FORMATS
from .help import explanation
from .screen import Screen, display_money as money

ERROR = "Не удалось получить полный результат. Проверьте подключение или повторите позже."


def account_label(account):
    return f"••••{account.number[-4:]} · {account.currency}"


def totals_text(values):
    totals = sums(values)
    return "\n".join(f"{money(value)} {unit}" for unit, value in totals.items()) or "—"


def chunk_lines(text, limit=3800):
    current = ""
    for line in text.split("\n"):
        line = line[:limit]
        if current and len(current) + len(line) + 1 > limit:
            yield current
            current = line
        else:
            current += ("\n" if current else "") + line
    if current:
        yield current


class Bot:
    def __init__(self, settings, clock=None):
        self.settings = settings
        self.button_key = secrets.token_bytes(32)
        self.clock = clock or (lambda: datetime.now(settings.zone).date())
        self.demo = DemoUI(settings, self.clock) if settings.demo else None

    def text(self, user, text):
        return self.demo.text(user, text) if self.demo else None

    def route(self, user, action):
        if self.demo:
            return self.demo.route(user, action)
        roles = self.settings.grants.get(user, {})
        if not roles:
            return Screen("Доступ закрыт. Обратитесь к администратору.")
        if action == "home":
            return Screen("FinanceBot\n\nВыберите организацию", tuple(
                (organization.name, f"org:{slug}")
                for slug, organization in self.settings.organizations.items() if slug in roles
            ) + (("Справка по FinanceBot", "help"),))
        if action == "help":
            return Screen(explanation(self.settings.openai_file, self.settings.openai_model),
                          (("‹ К организациям", "home"),))
        parts = action.split(":")
        if len(parts) < 2 or parts[1] not in roles:
            return Screen("Действие недоступно.", (("‹ К организациям", "home"),))
        operation, slug = parts[:2]
        organization = self.settings.organizations[slug]
        if operation == "org" and len(parts) == 2:
            return Screen(organization.name + "\n\nВыберите банк",
                          tuple((bank.label, f"bank:{slug}:{code}") for code, bank in organization.banks.items())
                          + (("‹ К организациям", "home"),))
        if len(parts) < 3 or parts[2] not in organization.banks:
            return Screen("Действие недоступно.", (("‹ К организациям", "home"),))
        code = parts[2]
        provider = organization.banks[code]
        target = f"{slug}:{code}"
        back = (("‹ К разделам банка", f"bank:{target}"),)
        header = f"{organization.name} · {provider.label}\n"
        exporter = roles[slug] == "exporter"
        try:
            return self.bank_screen(operation, parts[3:], provider, target, header, back, exporter)
        except DataError as error:
            return Screen(header + "\n" + str(error), back)
        except (KeyError, ValueError, TypeError, InvalidOperation, OSError, StopIteration, OverflowError):
            logging.warning("Bank action did not return valid data")
            return Screen(header + "\n" + ERROR, back)

    def account_key(self, target, account):
        value = f"{target}:{account.number}".encode()
        return blake2s(value, key=self.button_key, digest_size=5).hexdigest()

    def bank_screen(self, operation, args, provider, target, header, back, exporter):
        if operation == "bank" and not args:
            rows = [("💳 Баланс", f"balance:{target}")]
            if isinstance(provider, Alfa):
                rows.append(("Операции за сегодня", f"recent:{target}"))
            else:
                rows.append(("Поступления за неделю", f"incomes:{target}"))
            if exporter and provider.formats:
                rows.append(("📄 Скачать выписку", f"account:{target}"))
            rows.append(("‹ К банкам", "org:" + target.split(":")[0]))
            subtitle = "Песочница Альфа-Банка\n\n" if isinstance(provider, Alfa) else "\n"
            return Screen(header + subtitle + "Выберите раздел", tuple(rows))

        if operation in {"balance", "incomes", "recent"} and not args:
            if isinstance(provider, Alfa) != (operation == "recent") and operation != "balance":
                return Screen("Действие недоступно.", back)
            today = self.clock()
            accounts = checked_accounts(provider, today)
            if operation == "balance":
                balances = provider.balances(accounts, today)
                details = "\n".join(f"{account_label(a)} · {money(a.balance)}" for a in balances)
                totals = totals_text((a.currency, a.balance) for a in balances)
                return Screen(header + f"\nБаланс · {today:%d.%m.%Y}\n{details}\n\nИтого\n{totals}", back)
            if operation == "recent":
                buttons = tuple((account_label(a), f"activity:{target}:{self.account_key(target, a)}")
                                for a in accounts)
                return Screen(header + "\nВыберите счёт", buttons + back)
            start, end = bounds("week", today)
            rows = provider.incomes(accounts, start, end)
            details = []
            for account in accounts:
                own = [row for row in rows if row.account == account]
                details.extend(f"{row.day:%d.%m} · {account_label(account)} · {money(row.amount)} ({row.count} оп.)"
                               for row in own)
            total = totals_text((row.account.currency, row.amount) for row in rows)
            text = "\n".join(details) if details else "За период поступлений нет."
            return Screen(header + f"\nПоступления за неделю\n{start:%d.%m.%Y} — {end:%d.%m.%Y}\n\n"
                          + text + "\n\nИтого\n" + total, back)

        if operation == "activity" and len(args) == 1 and isinstance(provider, Alfa):
            today = self.clock()
            account = self.select(checked_accounts(provider, today), target, args[0], allow_all=False)[0]
            rows = provider.recent(account, today)
            text = "\n\n".join(f"{direction} · {money(value)} {account.currency}\n{purpose[:240]}"
                                 for direction, value, purpose in rows)
            return Screen(header + f"\n{account_label(account)}\nОперации · {today:%d.%m.%Y}\n"
                          + "До десяти операций с первой страницы\n\n" + (text or "Операций нет."), back)

        if not exporter or not provider.formats:
            return Screen("Действие недоступно.", back)
        if operation == "account" and not args:
            accounts = checked_accounts(provider, self.clock())
            buttons = tuple((account_label(a), f"fmt:{target}:{self.account_key(target, a)}") for a in accounts)
            return Screen(header + "\nВыберите счёт", buttons + (("Все счета", f"fmt:{target}:all"),) + back)
        if operation == "fmt" and len(args) == 1:
            selected = args[0]
            if selected != "all" and not re.fullmatch(r"[a-f0-9]{10}", selected):
                return Screen("Действие недоступно.", back)
            return Screen(header + "\nВыберите формат", tuple(
                (FORMATS[fmt], f"period:{target}:{selected}:{fmt}") for fmt in provider.formats
            ) + (("‹ К счетам", f"account:{target}"),))
        if operation == "period" and len(args) == 2 and args[1] in provider.formats:
            selected, fmt = args
            if selected != "all" and not re.fullmatch(r"[a-f0-9]{10}", selected):
                return Screen("Действие недоступно.", back)
            return Screen(header + "\nВыберите период", tuple(
                (label, f"file:{target}:{selected}:{fmt}:{period}") for period, label in PERIODS.items()
            ) + (("‹ К форматам", f"fmt:{target}:{selected}"),))
        if operation == "file" and len(args) == 3 and args[1] in provider.formats and args[2] in PERIODS:
            selected, fmt, period = args
            today = self.clock()
            accounts = self.select(checked_accounts(provider, today), target, selected)
            start, end = bounds(period, today)
            return Screen(header + f"\n{start:%d.%m.%Y} — {end:%d.%m.%Y}",
                          back, provider.export(accounts, start, end, fmt))
        return Screen("Действие недоступно.", back)

    def select(self, accounts, target, key, allow_all=True):
        if allow_all and key == "all":
            return accounts
        matching = [account for account in accounts if self.account_key(target, account) == key]
        if len(matching) == 1:
            return matching
        raise DataError("Счёт недоступен. Откройте меню заново.")


def checked_accounts(provider, today):
    accounts = sorted(provider.accounts(today), key=lambda account: account.number)
    if not accounts:
        raise DataError("Нет доступных счетов. Проверьте настройки подключения.")
    if len(accounts) > 12 or len({account.number for account in accounts}) != len(accounts):
        raise DataError("Банк вернул некорректный список счетов.")
    return accounts
