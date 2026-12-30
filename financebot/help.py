"""Локальная справка и опциональный запрос к OpenAI."""

import requests

from .banks import read_secret

HELP = (
    "Поступления отражают входящие операции за выбранный период. "
    "Остаток показывает средства на счёте. "
    "Итоги считаются отдельно по каждой валюте."
)
PROMPT = (
    "На русском языке в трёх коротких нейтральных "
    "предложениях объясни, чем остаток на счёте "
    "отличается от поступлений за период и почему "
    "суммы разных валют показывают отдельно. "
    "Не давай финансовых советов и не используй конкретные суммы."
)


def explanation(path: str | None, model: str | None) -> str:
    """Получить объяснение терминов или вернуть встроенную справку."""
    if path:
        try:
            with requests.Session() as session:
                session.trust_env = False
                response = session.post(
                    "https://api.openai.com/v1/responses",
                    headers={"Authorization": "Bearer " + read_secret(path)},
                    json={
                        "model": model,
                        "input": PROMPT,
                        "store": False,
                        "max_output_tokens": 400,
                    },
                    timeout=(5, 15),
                    allow_redirects=False,
                )
                if response.status_code == 200:
                    content = response.json()["output"]
                    text = "\n".join(
                        part["text"]
                        for item in content
                        if item["type"] == "message"
                        for part in item["content"]
                        if part["type"] == "output_text"
                    ).strip()
                    if text:
                        return "Справка OpenAI\n\n" + text[:1600]
        except (
            requests.RequestException,
            OSError,
            KeyError,
            TypeError,
            ValueError,
        ):
            pass
    return HELP
