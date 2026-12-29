import argparse
from dataclasses import replace
from datetime import date
import logging
import os
import signal
from zoneinfo import ZoneInfoNotFoundError

from .banks import read_secret
from .bot import Bot
from .settings import load
from .telegram import Telegram, TelegramError


def offline(settings, args):
    if not settings.demo:
        raise ValueError("Offline preview requires demo mode")
    # The in-process identity is never accepted by the Telegram transport.
    settings = replace(settings, grants={0: dict.fromkeys(settings.organizations, "exporter")},
                       openai_file=None, openai_model=None)
    bot = Bot(settings, (lambda: args.date) if getattr(args, "date", None) else None)
    if args.command == "demo":
        for action in ("home", "bank:demo1:demo", "balance:demo1:demo", "incomes:demo1:demo"):
            screen = bot.route(0, action)
            print(screen.text)
            if screen.buttons:
                print(" · ".join(label for label, _ in screen.buttons))
            print()
        return
    screen = bot.route(0, f"file:{args.organization}:demo:all:{args.format}:{args.period}")
    if not screen.document:
        raise RuntimeError(screen.text)
    with open(args.output, "xb", opener=private_file) as file:
        file.write(screen.document.data)
    print(f"Демонстрационная выписка сохранена в {args.output}")


def private_file(path, flags):
    return os.open(path, flags, 0o600)


def stop(_signal, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(prog="financebot")
    parser.add_argument("--version", action="version", version="FinanceBot 1.0.0")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("bot", help="Run the Telegram bot")
    demo = commands.add_parser("demo", help="Show the offline demo")
    demo.add_argument("--date", type=date.fromisoformat)
    export = commands.add_parser("demo-export", help="Write an offline synthetic report")
    export.add_argument("--organization", choices=("demo1", "demo2", "demo3", "demo4"), default="demo1")
    export.add_argument("--period", choices=("day", "yesterday", "week", "month", "year"), default="week")
    export.add_argument("--format", choices=("csv", "pdf"), required=True)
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
            parser.error("Telegram requires TELEGRAM_TOKEN_FILE and at least one valid access grant")
        else:
            telegram = Telegram(read_secret(settings.telegram_file))
            try:
                telegram.poll(Bot(settings))
            finally:
                telegram.close()
    except KeyboardInterrupt:
        return
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ZoneInfoNotFoundError, TelegramError):
        parser.exit(1, "FinanceBot could not start or complete the operation. Check configuration and access.\n")


if __name__ == "__main__":
    main()
