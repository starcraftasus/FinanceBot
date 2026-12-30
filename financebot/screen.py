"""Общий формат ответа и отображения денежных сумм в Telegram."""

from dataclasses import dataclass
from decimal import Decimal

from .core import Document

Button = tuple[str, str]
Buttons = tuple[Button, ...]


@dataclass(frozen=True)
class Screen:
    """Сообщение с кнопками и необязательным изображением или файлом."""

    text: str
    buttons: Buttons = ()
    document: Document | None = None
    photo: Document | None = None
    allow_download: bool = False


def display_money(value: Decimal) -> str:
    """Отформатировать сумму с русским десятичным разделителем."""
    return f"{value:,.2f}".replace(",", "\u202f").replace(".", ",")
