"""Меню, расчёты и личные сессии демо."""

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from .core import DataError, bounds, sums
from .demo import BANK_NAMES, HISTORY_DAYS, Book, Demo, Flow, summary
from .demo_documents import FORMATS, chart, export
from .help import explanation
from .screen import Button, Screen
from .screen import display_money as money
from .settings import Organization, Settings

Scope = tuple[str, str, str]

HOME = ("‹ К организациям", "home")
ALL = ("all", "all", "all")
PERIODS = {
    "day": "Сегодня",
    "yesterday": "Вчера",
    "week": "Эта неделя",
    "month": "Этот месяц",
    "history": "Последние 90 дней",
    "custom": "Выбрать даты",
}
NAME_CHOICES = (
    "ООО «Демо Север»",
    "ООО «Демо Маяк»",
    "ООО «Демо Орбита»",
    "ИП «Демо Компас»",
    "ООО «Демо Эскиз»",
    "ООО «Демо Парус»",
    "ООО «Демо Фонарь»",
    "ИП «Демо Чернила»",
    "ООО «Демо Точка»",
    "ООО «Демо Бумага»",
    "ООО «Демо Картон»",
    "ИП «Демо Набросок»",
)


def button(text: str, *parts: str) -> Button:
    """Собрать короткое действие Telegram для кнопки."""
    return text, ":".join(parts)


@dataclass
class Workspace:
    """Личная сессия демо с ролями и ожидаемым вводом."""

    organizations: dict[str, Organization[Demo]]
    roles: dict[str, str]
    can_create: bool
    counter: int = 100
    pending: tuple[str, Scope] | None = None

    def next_id(self, prefix: str) -> str:
        """Выдать следующий ключ внутри сессии демо."""
        self.counter += 1
        return f"{prefix}{self.counter}"


def bank_labels(organization: Organization[Demo]) -> Iterator[tuple[str, str]]:
    """Различить одноимённые подключения одной организации."""
    counts: dict[str, int] = {}
    for bank in organization.banks.values():
        counts[bank.label] = counts.get(bank.label, 0) + 1
    seen: dict[str, int] = {}
    for code, bank in organization.banks.items():
        seen[bank.label] = seen.get(bank.label, 0) + 1
        suffix = (
            f" · подключение {seen[bank.label]}"
            if counts[bank.label] > 1
            else ""
        )
        yield code, bank.label + suffix


def amounts(values: Mapping[str, Decimal]) -> str:
    """Показать остатки отдельными строками по валютам."""
    return (
        "\n".join(f"{money(value)} {unit}" for unit, value in values.items())
        or "Счетов пока нет"
    )


def flow_text(flows: Mapping[str, Flow]) -> str:
    """Подготовить сводку остатков и оборотов по валютам."""
    return "\n\n".join(
        f"{unit}\nНа начало · {money(row.opening)}\nПоступления "
        f"· {money(row.incoming)}\n"
        f"Расходы · {money(row.outgoing)}\nНа конец · {money(row.closing)}"
        for unit, row in flows.items()
    )


class DemoUI:
    """Маршрутизатор личных сессий демо и учебных выписок."""

    def __init__(self, settings: Settings, clock: Callable[[], date]) -> None:
        """Подключить исходные настройки и часы для периодов демо."""
        self.settings = settings
        self.clock = clock
        self.workspaces: dict[int, Workspace] = {}

    def workspace(self, user: int) -> Workspace | None:
        """Открыть личное пространство разрешённого пользователя."""
        roles = self.settings.grants.get(user)
        if not roles:
            return None
        if user not in self.workspaces:
            organizations = {
                slug: Organization(
                    org.name,
                    {
                        key: bank
                        for key, bank in org.banks.items()
                        if isinstance(bank, Demo)
                    },
                )
                for slug, org in self.settings.organizations.items()
                if slug in roles
            }
            self.workspaces[user] = Workspace(
                organizations, roles.copy(), "exporter" in roles.values()
            )
        return self.workspaces[user]

    def route(self, user: int, action: str) -> Screen:
        """Обработать кнопку для доступных организаций."""
        ws = self.workspace(user)
        if ws is None:
            return Screen("Доступ закрыт. Обратитесь к администратору.")
        ws.pending = None
        op, *args = action.split(":")
        try:
            if op == "home" and not args:
                return self.home(ws)
            if op == "org" and len(args) == 1:
                return self.organization(ws, args[0])
            if op == "bank" and len(args) == 2:
                return self.bank(ws, *args)
            if op in {
                "balance",
                "operations",
                "analytics",
                "compare",
                "export",
                "format",
            }:
                return self.section(ws, op, args)
            if op in {"period", "run"}:
                return self.report_action(ws, op, args)
            if op in {"help", "assistant"}:
                return self.assistant(ws, args)
            if op in {
                "addorg",
                "editorg",
                "addbank",
                "editbank",
                "name",
                "brand",
                "remove",
                "reset",
            }:
                return self.edit(user, ws, op, args)
        except (DataError, KeyError) as error:
            text = (
                str(error)
                if isinstance(error, DataError)
                else "Этот раздел недоступен. Откройте меню заново."
            )
            return Screen(text, (HOME,))
        return Screen("Действие недоступно. Откройте меню заново.", (HOME,))

    def text(self, user: int, text: str) -> Screen | None:
        """Проверить введённый диапазон дат для ожидающего запроса."""
        ws = self.workspace(user)
        if not ws or ws.pending is None:
            return None
        purpose, scope = ws.pending
        back = (button("‹ К выбору периода", "period", purpose, *scope), HOME)
        end_limit = self.clock()
        start_limit = end_limit - timedelta(days=HISTORY_DAYS - 1)
        try:
            match = re.fullmatch(
                r"(\d{2}\.\d{2}\.\d{4})\s*[-–—]\s*(\d{2}\.\d{2}\.\d{4})", text
            )
            if not match:
                raise ValueError()
            start, end = (
                datetime.strptime(value, "%d.%m.%Y").date()
                for value in match.groups()
            )
        except ValueError:
            return Screen(
                "Введите две даты в формате ДД.ММ.ГГГГ — ДД.ММ.ГГГГ.", back
            )
        if not start_limit <= start <= end <= end_limit:
            return Screen(
                f"Выберите даты с {start_limit:%d.%m.%Y} "
                f"по {end_limit:%d.%m.%Y}. "
                "Дата начала должна быть раньше "
                "даты окончания или совпадать с ней.",
                back,
            )
        ws.pending = None
        try:
            return self.result(ws, purpose, scope, start, end)
        except DataError as error:
            return Screen(str(error), back)

    def home(self, ws: Workspace) -> Screen:
        """Показать общий остаток и список доступных организаций."""
        rows = [
            button("📊 Общая аналитика", "analytics", *ALL),
            button("Сравнить организации", "compare", *ALL),
            button("AI-помощник", "help"),
        ]
        if ws.can_create:
            rows += [
                button("📄 Документы", "export", *ALL),
                button("Сбросить демо", "reset"),
            ]
        rows.extend(
            button(org.name, "org", slug)
            for slug, org in ws.organizations.items()
        )
        if ws.can_create:
            rows.append(button("➕ Добавить организацию", "addorg"))
        total = amounts(
            sums(
                (book.ledger.unit, book.ledger.balance(self.clock()))
                for book in self.books(ws, ALL)
            )
        )
        return Screen(
            f"FinanceBot · Демо\n\nОбщий "
            f"остаток\n{total}\n\nОрганизации и разделы",
            tuple(rows),
        )

    def organization(self, ws: Workspace, slug: str) -> Screen:
        """Показать остатки и банковские подключения организации."""
        org = ws.organizations[slug]
        scope = (slug, "all", "all")
        rows = [button("📊 Аналитика организации", "analytics", *scope)]
        if ws.roles[slug] == "exporter":
            rows += [
                button("📄 Документы организации", "format", *scope),
                button("Изменить организацию", "editorg", slug),
            ]
        rows.append(HOME)
        rows.extend(
            button(label, "bank", slug, code)
            for code, label in bank_labels(org)
        )
        if ws.roles[slug] == "exporter":
            rows.append(button("➕ Добавить банк", "addbank", slug))
        total = amounts(
            sums(
                (book.ledger.unit, book.ledger.balance(self.clock()))
                for book in self.books(ws, scope)
            )
        )
        return Screen(
            f"{org.name}\n\nОстатки организации\n{total}\n\nВыберите банк",
            tuple(rows),
        )

    def bank(self, ws: Workspace, slug: str, code: str) -> Screen:
        """Показать доступные действия для демонстрационного банка."""
        org = ws.organizations[slug]
        label = dict(bank_labels(org))[code]
        scope = (slug, code, "all")
        rows = [
            button("💳 Счета и остатки", "balance", *scope),
            button("Последние операции", "operations", *scope),
            button("📊 Аналитика банка", "analytics", *scope),
        ]
        if ws.roles[slug] == "exporter":
            rows += [
                button("📄 Документы банка", "export", *scope),
                button("Изменить банк", "editbank", slug, code),
            ]
        rows.append(button("‹ К банкам", "org", slug))
        return Screen(f"{label}\n{org.name}\n\nВыберите раздел", tuple(rows))

    def books(
        self, ws: Workspace, scope: Scope, exporting: bool = False
    ) -> list[Book]:
        """Выбрать синтетические счета по правам пользователя.

        Для общей выгрузки исключаются организации с ролью viewer.
        Для явно выбранной организации отсутствие права выгрузки
        возвращает ошибку, а не отчёт без данных.
        """
        slug, code, account = scope
        if exporting and not ws.can_create:
            raise DataError("Документы доступны с правом выгрузки.")
        organizations: Iterable[tuple[str, Organization[Demo]]]
        if slug == "all":
            if code != "all" or account != "all":
                raise DataError("Выберите организацию и банк.")
            organizations = ws.organizations.items()
        else:
            if slug not in ws.organizations or (
                exporting and ws.roles[slug] != "exporter"
            ):
                raise DataError("Действие недоступно для этой организации.")
            organizations = ((slug, ws.organizations[slug]),)
        result = []
        for key, org in organizations:
            if exporting and ws.roles[key] != "exporter":
                continue
            if code != "all" and code not in org.banks:
                raise DataError(
                    "Банк больше недоступен. Откройте список банков."
                )
            if code == "all" and account != "all":
                raise DataError("Выберите банк для этого счёта.")
            for bank_key, label in bank_labels(org):
                if code != "all" and bank_key != code:
                    continue
                for index, ledger in enumerate(org.banks[bank_key].accounts):
                    if account in {"all", str(index)}:
                        result.append(Book(org.name, label, ledger))
        return result

    def scope_name(
        self, ws: Workspace, scope: Scope, exporting: bool = False
    ) -> str:
        """Сформировать понятное название области отчёта."""
        slug, code, account = scope
        if slug == "all":
            return (
                "Организации с правом выгрузки"
                if exporting
                else "Все доступные организации"
            )
        org = ws.organizations[slug]
        if code == "all":
            return org.name
        bank = dict(bank_labels(org))[code]
        account_text = (
            ""
            if account == "all"
            else f"\n{org.banks[code].accounts[int(account)].label}"
        )
        return f"{org.name} · {bank}{account_text}"

    def back(self, scope: Scope) -> Button:
        """Построить кнопку возврата к ближайшему разделу."""
        slug, code, _ = scope
        if slug == "all":
            return HOME
        return (
            button("‹ К организации", "org", slug)
            if code == "all"
            else button("‹ К банку", "bank", slug, code)
        )

    def section(self, ws: Workspace, op: str, args: list[str]) -> Screen:
        """Открыть данные счёта или параметры выгрузки."""
        if len(args) != 3:
            raise DataError("Откройте раздел из меню.")
        scope = (args[0], args[1], args[2])
        exporting = op in {"export", "format"}
        if op == "compare" and scope != ALL:
            raise DataError("Сравнение доступно из списка организаций.")
        books = self.books(ws, scope, exporting)
        if not books:
            raise DataError("Нет доступных счетов для этого раздела.")
        title = self.scope_name(ws, scope, exporting)
        back = self.back(scope)
        today = self.clock()
        slug, code, account_key = scope
        if op == "balance":
            values = [
                (book.ledger.unit, book.ledger.balance(today))
                for book in books
            ]
            lines = "\n".join(
                f"{book.ledger.label}\n{money(value)} {unit}"
                for book, (unit, value) in zip(books, values, strict=True)
            )
            return Screen(
                f"Счета и остатки · {today:%d.%m.%Y}\n{title}\n\n{lines}\n\n"
                f"Итого по валютам\n{amounts(sums(values))}",
                (back,),
            )
        if op == "operations":
            start = today - timedelta(days=29)
            transactions = sorted(
                (
                    row
                    for book in books
                    for row in book.ledger.transactions(start, today)
                ),
                key=lambda row: row.day,
                reverse=True,
            )[:10]
            detail = "\n\n".join(
                f"{row.day:%d.%m.%Y} · "
                f"{'+' if row.credit else '−'}{money(row.amount)} "
                f"{row.currency}\n{row.party} · {row.purpose}"
                for row in transactions
            )
            detail = detail or "За последние 30 дней операций нет."
            return Screen(f"Последние операции\n{title}\n\n{detail}", (back,))
        if op in {"analytics", "compare"}:
            return self.periods(ws, op, scope)
        if op == "export" and scope == ALL:
            rows = [
                button("Все организации с правом выгрузки", "format", *ALL)
            ]
            rows.extend(
                button(org.name, "format", slug, "all", "all")
                for slug, org in ws.organizations.items()
                if ws.roles[slug] == "exporter"
            )
            return Screen(
                "Документы · Демо\n\nВыберите организации для выгрузки",
                tuple(rows) + (HOME,),
            )
        if op == "export" and code != "all" and account_key == "all":
            rows = [
                button(book.ledger.label, "format", slug, code, str(index))
                for index, book in enumerate(books)
            ]
            return Screen(
                f"Документы · Демо\n{title}\n\nВыберите счёт",
                tuple(rows)
                + (button("Все счета банка", "format", *scope), back),
            )
        format_buttons = tuple(
            button(label, "period", fmt, *scope)
            for fmt, label in FORMATS.items()
            if fmt != "1c" or any(book.ledger.unit == "RUB" for book in books)
        )
        previous = (
            button("‹ К документам", "export", slug, code, "all")
            if code != "all" or slug == "all"
            else back
        )
        return Screen(
            f"Формат документа · Демо\n{title}\n\nВыберите формат",
            format_buttons + (previous,),
        )

    def periods(self, ws: Workspace, purpose: str, scope: Scope) -> Screen:
        """Показать календарные периоды для выбранного действия."""
        title = self.scope_name(ws, scope, purpose in FORMATS)
        back = (
            button("‹ К форматам", "format", *scope)
            if purpose in FORMATS
            else self.back(scope)
        )
        section = "Сравнение" if purpose == "compare" else "Демо"
        return Screen(
            f"Период · {section}\n{title}\n\nВыберите даты",
            tuple(
                button(label, "run", purpose, *scope, period)
                for period, label in PERIODS.items()
            )
            + (back,),
        )

    def report_action(self, ws: Workspace, op: str, args: list[str]) -> Screen:
        """Подготовить отчёт или запросить произвольные даты."""
        if len(args) != (4 if op == "period" else 5) or args[0] not in {
            *FORMATS,
            "analytics",
            "compare",
        }:
            raise DataError("Откройте раздел из меню.")
        purpose = args[0]
        scope = (args[1], args[2], args[3])
        if purpose == "compare" and scope != ALL:
            raise DataError("Сравнение доступно из списка организаций.")
        if not self.books(ws, scope, purpose in FORMATS):
            raise DataError("Нет доступных счетов для этого раздела.")
        if op == "period":
            return self.periods(ws, purpose, scope)
        period = args[-1]
        if period not in PERIODS:
            raise DataError("Выберите период из меню.")
        today = self.clock()
        if period == "custom":
            ws.pending = (purpose, scope)
            minimum = today - timedelta(days=HISTORY_DAYS - 1)
            return Screen(
                f"Произвольный период\n\nДоступны даты с "
                f"{minimum:%d.%m.%Y} по {today:%d.%m.%Y}.\n"
                "Введите обе даты одним сообщением "
                "в формате ДД.ММ.ГГГГ — ДД.ММ.ГГГГ.",
                (button("Отмена", "period", purpose, *scope),),
            )
        start, end = (
            (today - timedelta(days=89), today)
            if period == "history"
            else bounds(period, today)
        )
        return self.result(ws, purpose, scope, start, end)

    def result(
        self, ws: Workspace, purpose: str, scope: Scope, start: date, end: date
    ) -> Screen:
        """Рассчитать аналитику или сформировать нужное вложение."""
        exporting = purpose in FORMATS
        books = self.books(ws, scope, exporting)
        title = self.scope_name(ws, scope, exporting)
        dates = f"{start:%d.%m.%Y} — {end:%d.%m.%Y}"
        back = (
            button("‹ Изменить период", "period", purpose, *scope),
            self.back(scope),
        )
        if exporting:
            document = export(books, start, end, purpose)
            note = (
                "\nВ TXT включены только рублёвые счета."
                if purpose == "1c"
                else ""
            )
            return Screen(
                f"Демонстрационный файл готов\n{title}\n{dates}{note}",
                back,
                document=document,
                allow_download=True,
            )
        if purpose == "compare":
            by_unit: dict[str, list[str]] = {}
            for slug, org in ws.organizations.items():
                values = summary(
                    self.books(ws, (slug, "all", "all")), start, end
                )
                for unit, flow in values.items():
                    delta = flow.closing - flow.opening
                    sign = "+" if delta > 0 else ""
                    by_unit.setdefault(unit, []).append(
                        f"{org.name} · {money(flow.closing)} "
                        f"· {sign}{money(delta)}"
                    )
            detail = "\n\n".join(
                "\n".join([unit, *lines]) for unit, lines in by_unit.items()
            )
            return Screen(
                f"Сравнение организаций · Демо\n{dates}\n"
                f"Остаток на конец и изменение за период\n\n{detail}",
                back,
            )
        flows = summary(books, start, end)
        return Screen(
            f"Движение денег · Демо\n{title}\n{dates}\n\n{flow_text(flows)}",
            back,
            photo=chart(books, start, end),
        )

    def assistant(self, ws: Workspace, args: list[str]) -> Screen:
        """Показать ответ демо или справку о терминах."""
        back = (button("‹ К помощнику", "help"), HOME)
        if not args:
            rows = [
                button("Сколько денег на счетах?", "assistant", "balance"),
                button("Что изменилось за неделю?", "assistant", "week"),
            ]
            if self.settings.openai_file and self.settings.openai_model:
                rows.append(
                    button("Справка OpenAI о терминах", "assistant", "openai")
                )
            return Screen(
                "AI-помощник · Демо\n\nОтветы формируются "
                "из вымышленных операций по готовым "
                "сценариям. Это демонстрация без генерации OpenAI.",
                tuple(rows) + (HOME,),
            )
        if (
            args == ["openai"]
            and self.settings.openai_file
            and self.settings.openai_model
        ):
            return Screen(
                explanation(
                    self.settings.openai_file, self.settings.openai_model
                ),
                back,
            )
        today = self.clock()
        books = self.books(ws, ALL)
        if args == ["balance"]:
            detail = amounts(
                sums(
                    (book.ledger.unit, book.ledger.balance(today))
                    for book in books
                )
            )
            return Screen(
                f"Демо-ответ · по синтетическим "
                f"данным\n\nОстатки на {today:%d.%m.%Y}\n{detail}",
                back,
            )
        if args == ["week"]:
            start, end = bounds("week", today)
            detail = "\n".join(
                f"{unit} · изменение "
                f"{'+' if flow.closing >= flow.opening else ''}"
                f"{money(flow.closing - flow.opening)}"
                for unit, flow in summary(books, start, end).items()
            )
            return Screen(
                f"Демо-ответ · по синтетическим "
                f"данным\n\nИзменение остатков за неделю\n"
                f"{detail or 'Счетов пока нет'}",
                back,
            )
        raise DataError("Выберите вопрос из меню помощника.")

    def edit(
        self, user: int, ws: Workspace, op: str, args: list[str]
    ) -> Screen:
        """Изменить или сбросить личный демо-набор с проверкой прав."""
        if not ws.can_create:
            raise DataError("Изменение демо доступно с правом выгрузки.")
        if op == "reset" and not args:
            return Screen(
                "Сбросить ваш демо-набор?\n\nВернутся "
                "исходные организации и банки, "
                "доступные по вашим правам.",
                (button("Сбросить мой набор", "reset", "yes"), HOME),
            )
        if op == "reset" and args == ["yes"]:
            del self.workspaces[user]
            fresh = self.workspace(user)
            if fresh is None:
                raise DataError("Доступ к демонстрации закрыт.")
            return self.home(fresh)
        if op == "addorg" and not args:
            return self.name_menu(ws, "new")
        slug = args[0] if args else ""
        org = ws.organizations.get(slug)
        if op == "name" and slug == "new" and len(args) == 2:
            name = self.known_name(ws, args[1])
            slug = ws.next_id("o")
            ws.organizations[slug] = Organization(name, {})
            ws.roles[slug] = "exporter"
            return self.organization(ws, slug)
        if org is None or ws.roles[slug] != "exporter":
            raise DataError("Изменение этой организации недоступно.")
        back = button("‹ К организации", "org", slug)
        if op == "editorg" and len(args) == 1:
            screen = self.name_menu(ws, slug)
            return replace(
                screen,
                buttons=screen.buttons[:-1]
                + (button("Удалить организацию", "remove", slug), back),
            )
        if op == "name" and len(args) == 2:
            ws.organizations[slug] = replace(
                org, name=self.known_name(ws, args[1])
            )
            return self.organization(ws, slug)
        if op == "addbank" and len(args) == 1:
            if len(org.banks) >= 6:
                raise DataError(
                    "В демо можно добавить до шести "
                    "подключений на организацию."
                )
            return Screen(
                f"Новый демо-банк\n{org.name}\n\nВыберите банк",
                tuple(
                    button(label, "brand", slug, "new", code)
                    for code, label in BANK_NAMES.items()
                )
                + (back,),
            )
        if op == "editbank" and len(args) == 2 and args[1] in org.banks:
            bank = args[1]
            return Screen(
                f"Изменить банк\n{org.name} · "
                f"{org.banks[bank].label}\n\nВыберите название",
                tuple(
                    button(label, "brand", slug, bank, code)
                    for code, label in BANK_NAMES.items()
                    if code != org.banks[bank].brand
                )
                + (
                    button("Удалить банк", "remove", slug, bank),
                    button("‹ К банку", "bank", slug, bank),
                ),
            )
        if op == "brand" and len(args) == 3 and args[2] in BANK_NAMES:
            bank, brand = args[1:]
            if bank == "new" and len(org.banks) < 6:
                bank = ws.next_id("b")
                org.banks[bank] = Demo(ws.counter, brand)
            elif bank in org.banks:
                org.banks[bank] = replace(
                    org.banks[bank],
                    brand=brand,
                    foreign_unit=org.banks[bank].accounts[1].unit,
                )
            else:
                raise DataError(
                    "Подключение недоступно. Откройте список банков."
                )
            return self.bank(ws, slug, bank)
        if op == "remove" and len(args) in {1, 2, 3}:
            bank = args[1] if len(args) > 1 else "all"
            if bank != "all" and bank not in org.banks:
                raise DataError("Этот банк уже удалён.")
            if len(args) < 3:
                label = (
                    org.name
                    if bank == "all"
                    else f"{org.name} · {dict(bank_labels(org))[bank]}"
                )
                return Screen(
                    f"Удалить из вашего демо-набора?\n\n{label}",
                    (button("Удалить", "remove", slug, bank, "yes"), back),
                )
            if args[2] == "yes":
                if bank == "all":
                    del ws.organizations[slug]
                    del ws.roles[slug]
                    return self.home(ws)
                del org.banks[bank]
                return self.organization(ws, slug)
        raise DataError("Действие недоступно. Откройте меню заново.")

    def name_menu(self, ws: Workspace, slug: str) -> Screen:
        """Показать свободные вымышленные названия для организации."""
        used = {org.name for org in ws.organizations.values()}
        rows = tuple(
            button(name, "name", slug, str(index))
            for index, name in enumerate(NAME_CHOICES)
            if name not in used
        )
        back = (
            HOME if slug == "new" else button("‹ К организации", "org", slug)
        )
        title = (
            "Новая демо-организация"
            if slug == "new"
            else f"Изменить организацию\n{ws.organizations[slug].name}"
        )
        return Screen(
            f"{title}\n\nВыберите вымышленное название", rows + (back,)
        )

    def known_name(self, ws: Workspace, key: str) -> str:
        """Проверить, что выбранное демо-название доступно."""
        for index, name in enumerate(NAME_CHOICES):
            if key == str(index) and all(
                org.name != name for org in ws.organizations.values()
            ):
                return name
        raise DataError("Это название уже занято. Выберите другое.")
