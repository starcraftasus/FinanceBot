"""Загрузка организаций, ролей и параметров развёртывания FinanceBot."""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from .banks import BankAdapter, create_provider
from .demo import BANK_NAMES, Demo

IDENTIFIER = re.compile(r"[a-z][a-z0-9_-]{0,15}")


@dataclass
class Organization[Provider: Demo | BankAdapter]:
    """Организация с названием и ключами подключений."""

    name: str
    banks: dict[str, Provider]


@dataclass
class Settings:
    """Проверенные настройки, организации и права Telegram."""

    demo: bool
    zone: ZoneInfo
    organizations: dict[str, Organization[Demo | BankAdapter]]
    grants: dict[int, dict[str, str]]
    telegram_file: str | None
    openai_file: str | None
    openai_model: str | None


def load() -> Settings:
    """Загрузить конфигурацию и проверить права до запуска бота.

    Demo подставляет синтетические банки, даже если в конфигурации
    описаны рабочие подключения. Без явно выданной роли пользователь
    не получает доступ к организациям.
    """
    mode = os.getenv("FINANCEBOT_MODE", "demo")
    if mode not in {"demo", "live"}:
        raise ValueError("Invalid FinanceBot mode")
    config_path = os.getenv("FINANCEBOT_CONFIG")
    config = (
        json.loads(Path(config_path).read_text(encoding="utf-8"))
        if config_path
        else {}
    )
    zone = ZoneInfo(config.get("timezone", "Europe/Moscow"))
    telegram_file = os.getenv("TELEGRAM_TOKEN_FILE") or None
    openai_file = os.getenv("OPENAI_API_KEY_FILE") or None
    openai_model = os.getenv("OPENAI_MODEL") or None
    if bool(openai_file) != bool(openai_model):
        raise ValueError("Configure both the OpenAI key file and model")
    organizations: dict[str, Organization[Demo | BankAdapter]] = {}
    if mode == "demo":
        for index in range(1, 5):
            prefix = "ООО" if index < 4 else "ИП"
            organizations[f"demo{index}"] = Organization(
                f"{prefix} «Тест {index}»",
                {
                    brand: Demo(index * 10 + offset, brand)
                    for offset, brand in enumerate(BANK_NAMES, 1)
                },
            )
    else:
        for slug, entry in config["organizations"].items():
            if (
                not IDENTIFIER.fullmatch(slug)
                or not 1 <= len(entry["name"]) <= 80
            ):
                raise ValueError("Invalid organization identifier or name")
            banks: dict[str, Demo | BankAdapter] = {}
            for code, bank in entry["banks"].items():
                if not IDENTIFIER.fullmatch(code):
                    raise ValueError("Invalid bank identifier")
                banks[code] = create_provider(bank["kind"], bank, zone)
            if not banks or len(banks) > 12:
                raise ValueError(
                    "Expected one to twelve banks per organization"
                )
            organizations[slug] = Organization(entry["name"], banks)
        if not organizations or len(organizations) > 20:
            raise ValueError("Expected one to twenty organizations")
    grants = {}
    for user, roles in config.get("access", {}).items():
        if not re.fullmatch(r"[1-9][0-9]{0,15}", user) or int(user) >= 2**52:
            raise ValueError("Invalid Telegram user identifier")
        if not isinstance(roles, dict) or any(
            key not in organizations or role not in {"viewer", "exporter"}
            for key, role in roles.items()
        ):
            raise ValueError("Invalid access grant")
        grants[int(user)] = roles
    return Settings(
        mode == "demo",
        zone,
        organizations,
        grants,
        telegram_file,
        openai_file,
        openai_model,
    )
