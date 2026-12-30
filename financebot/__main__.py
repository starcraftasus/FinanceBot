"""Командная строка Telegram-бота и автономного демо."""

import argparse
import logging
import os
import signal
from dataclasses import replace
from datetime import date, timedelta
from types import FrameType
from zoneinfo import ZoneInfoNotFoundError

from .banks import read_secret
from .bot import Bot
from .core import DataError, bounds
from .demo import HISTORY_DAYS
from .demo_documents import export as demo_export
from .settings import Settings, load
from .telegram import Telegram, TelegramError


def offline(settings: Settings, args: argparse.Namespace) -> None:
    """Показать автономное демо или сохранить синтетический отчёт.

    Пробный запуск работает с внутренним пользователем и не открывает
    внешние подключения. Отчёт создаётся только по свободному пути.
    """
    if not settings.demo:
        raise ValueError("Offline preview requires demo mode")
    # Внутренний идентификатор 0 не принимается транспортом Telegram.
    settings = replace(
        settings,
        grants={0: dict.fromkeys(settings.organizations, "exporter")},
        openai_file=None,
        openai_model=None,
    )
    bot = Bot(
        settings, (lambda: args.date) if getattr(args, "date", None) else None
    )
    if args.command == "demo":
        for action in (
            "home",
            "org:demo1",
            "bank:demo1:tbank",
            "balance:demo1:tbank:all",
            "run:analytics:demo1:tbank:all:week",
            "help",
        ):
            screen = bot.route(0, action)
            print(screen.text)
            if screen.buttons:
                print(" · ".join(label for label, _ in screen.buttons))
            print()
        return
    today = bot.clock()
    if args.start or args.end:
        if not (
            args.start
            and args.end
            and today - timedelta(days=HISTORY_DAYS - 1)
            <= args.start
            <= args.end
            <= today
        ):
            raise DataError("Укажите обе даты в пределах последних 180 дней.")
        start, end = args.start, args.end
    else:
        start, end = (
            (today - timedelta(days=89), today)
            if args.period == "history"
            else bounds(args.period, today)
        )
    account = {"rub": "0", "fx": "1", "all": "all"}[args.account]
    demo = bot.demo
    workspace = demo.workspace(0) if demo else None
    if demo is None or workspace is None:
        raise DataError("Не удалось открыть демонстрационную сессию.")
    books = demo.books(
        workspace, (args.organization, args.bank, account), exporting=True
    )
    document = demo_export(
        books, start, end, "1c" if args.format == "txt" else args.format
    )
    with open(args.output, "xb", opener=private_file) as file:
        file.write(document.data)
    print(f"Демонстрационный файл сохранён в {args.output}")


def private_file(path: str, flags: int) -> int:
    """Создать файл отчёта с правами 0600."""
    return os.open(path, flags, 0o600)


def stop(_signal: int, _frame: FrameType | None) -> None:
    """Завершить процесс через общий обработчик прерывания."""
    raise KeyboardInterrupt


def main() -> None:
    """Разобрать параметры CLI и запустить выбранный режим."""
    parser = argparse.ArgumentParser(prog="financebot")
    parser.add_argument(
        "--version", action="version", version="FinanceBot 1.0.0"
    )
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("bot", help="Run the Telegram bot")
    demo = commands.add_parser("demo", help="Show the offline demo")
    demo.add_argument("--date", type=date.fromisoformat)
    export = commands.add_parser(
        "demo-export", help="Write an offline synthetic report"
    )
    export.add_argument(
        "--organization",
        choices=("demo1", "demo2", "demo3", "demo4", "all"),
        default="demo1",
    )
    export.add_argument(
        "--bank", choices=("all", "tbank", "sber", "alfa"), default="all"
    )
    export.add_argument(
        "--account", choices=("all", "rub", "fx"), default="all"
    )
    export.add_argument(
        "--period",
        choices=("day", "yesterday", "week", "month", "year", "history"),
        default="week",
    )
    export.add_argument("--start", type=date.fromisoformat)
    export.add_argument("--end", type=date.fromisoformat)
    export.add_argument(
        "--format", choices=("csv", "pdf", "xlsx", "1c", "txt"), required=True
    )
    export.add_argument("--date", type=date.fromisoformat)
    export.add_argument("--output", required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, stop)
    try:
        settings = load()
        if args.command in {"demo", "demo-export"}:
            offline(settings, args)
        elif not settings.telegram_file or not any(settings.grants.values()):
            parser.error(
                "Telegram requires TELEGRAM_TOKEN_FILE "
                "and at least one valid access grant"
            )
        else:
            telegram = Telegram(read_secret(settings.telegram_file))
            try:
                telegram.poll(Bot(settings))
            finally:
                telegram.close()
    except KeyboardInterrupt:
        return
    except DataError as error:
        parser.exit(1, f"{error}\n")
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        ZoneInfoNotFoundError,
        TelegramError,
    ):
        parser.exit(
            1,
            "FinanceBot could not start or complete the "
            "operation. Check configuration and access.\n",
        )


if __name__ == "__main__":
    main()
