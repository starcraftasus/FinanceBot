from dataclasses import dataclass

from .core import Document


@dataclass(frozen=True)
class Screen:
    text: str
    buttons: tuple[tuple[str, str], ...] = ()
    document: Document | None = None
    photo: Document | None = None
    allow_download: bool = False


def display_money(value):
    return f"{value:,.2f}".replace(",", "\u202f").replace(".", ",")
