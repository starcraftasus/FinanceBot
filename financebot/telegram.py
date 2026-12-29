import logging
import re
import time

import requests

from .bot import chunk_lines


class TelegramError(Exception):
    pass


class Telegram:
    def __init__(self, token):
        if not re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{20,100}", token):
            raise ValueError("Invalid Telegram bot token")
        self.base = f"https://api.telegram.org/bot{token}/"
        self.session = requests.Session()
        self.session.trust_env = False

    def close(self):
        self.session.close()

    def api(self, method, data=None, files=None):
        try:
            with self.session.post(self.base + method, json=data if files is None else None,
                                   data=data if files else None, files=files,
                                   timeout=(8, 55), allow_redirects=False) as response:
                if response.status_code != 200:
                    raise TelegramError()
                payload = response.json()
                if payload["ok"] is not True:
                    raise TelegramError()
                return payload["result"]
        except (requests.RequestException, ValueError, KeyError, TypeError):
            raise TelegramError() from None

    def publish(self, chat, screen):
        chunks = list(chunk_lines(screen.text))
        keyboard = []
        for label, callback in screen.buttons:
            button = {"text": label, "callback_data": callback}
            if label.startswith("➕"):
                button["style"] = "primary"
            elif label in {"Удалить", "Сбросить мой набор"}:
                button["style"] = "danger"
            keyboard.append([button])
        markup = {"inline_keyboard": keyboard}
        for index, chunk in enumerate(chunks):
            data = {"chat_id": chat, "text": chunk, "protect_content": True,
                    "link_preview_options": {"is_disabled": True}}
            if index == len(chunks) - 1 and screen.buttons:
                data["reply_markup"] = markup
            self.api("sendMessage", data)
        if screen.photo:
            self.api("sendPhoto", {"chat_id": chat}, {"photo": (screen.photo.name, screen.photo.data)})
        if screen.document:
            document = screen.document
            try:
                self.api("sendDocument", {"chat_id": chat,
                                          "protect_content": "false" if screen.allow_download else "true"},
                         {"document": (document.name, document.data)})
            except TelegramError:
                self.api("sendMessage", {"chat_id": chat, "protect_content": True,
                                         "text": "Не удалось отправить файл. Повторите выгрузку из меню."})
                raise


    def update(self, bot, update):
        call = update.get("callback_query")
        message = call.get("message", {}) if call else update.get("message", {})
        sender = call.get("from", {}) if call else message.get("from", {})
        chat = message.get("chat", {})
        user = sender.get("id")
        if call:
            try:
                self.api("answerCallbackQuery", {"callback_query_id": call["id"]})
            except TelegramError:
                logging.info("Telegram callback acknowledgement failed")
        if chat.get("type") != "private" or type(user) is not int or user <= 0 or chat.get("id") != user:
            return
        if call:
            action = call.get("data")
            if not isinstance(action, str) or not re.fullmatch(r"[a-z0-9:_-]{1,64}", action):
                return
        else:
            text = message.get("text", "").strip()
            command = text.split(maxsplit=1)[0].split("@", 1)[0] if text else ""
            action = {"/start": "home", "/help": "help"}.get(command)
            if action is None:
                screen = bot.text(user, text)
                if screen is not None:
                    self.publish(user, screen)
                return
        self.publish(user, bot.route(user, action))

    def poll(self, bot):
        offset = 0
        delay = 1
        self.api("getMe")
        # Never act on an old queue after a deployment or permission change.
        self.api("deleteWebhook", {"drop_pending_updates": True})
        while True:
            try:
                updates = self.api("getUpdates", {"offset": offset, "timeout": 25, "limit": 20,
                                                  "allowed_updates": ["message", "callback_query"]})
            except TelegramError:
                logging.warning("Telegram polling failed. Retrying.")
                time.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            delay = 1
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    self.update(bot, update)
                except TelegramError:
                    logging.warning("Telegram could not deliver a reply")
