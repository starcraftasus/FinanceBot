from dataclasses import replace
from datetime import date, datetime, time as midnight, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
from zipfile import ZIP_STORED, ZipFile, is_zipfile

import requests

from .core import Account, DataError, Document, Income, Transaction, activity, amount, currency, days
from .exports import report

TBANK = "https://business.tbank.ru/openapi"
SBER = "https://fintech.sberbank.ru:9443/fintech/api"
SBER_FILES = "https://apifiles.sberbank.ru:9443"
ALFA = "https://sandbox.alfabank.ru"
MAX_DOCUMENT = 40_000_000


def read_secret(path):
    value = Path(path).read_text(encoding="utf-8").strip()
    if not value or not value.isascii() or any(char.isspace() for char in value):
        raise ValueError("Invalid secret file")
    return value


class BankHTTP:
    def __init__(self, token_file, cert=None, ca=True, pace=0):
        self.token_file = token_file
        self.cert = cert
        self.ca = ca
        self.pace = pace
        self.next_request = 0

    def get(self, url, params=None, binary=False, deadline=None):
        deadline = deadline or (time.monotonic() + 40)
        time.sleep(max(0, min(self.next_request, deadline) - time.monotonic()))
        self.next_request = time.monotonic() + self.pace
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise DataError("Истекло время запроса к банку.")
        try:
            token = read_secret(self.token_file)
            with requests.Session() as session:
                session.trust_env = False
                headers = {"Authorization": f"Bearer {token}", "Accept": "*/*" if binary else "application/json"}
                with session.get(url, params=params, headers=headers, allow_redirects=False, stream=True,
                                 timeout=(min(5, remaining), min(10, remaining)),
                                 cert=self.cert, verify=self.ca) as response:
                    if response.status_code != 200:
                        messages = {
                            401: "Срок действия или доступ токена банка. Обратитесь к администратору.",
                            403: "Банк отклонил запрос. Проверьте права подключения.",
                            404: "Банк сообщил, что данные недоступны.",
                            429: "Банк ограничил частоту запросов. Повторите позже.",
                        }
                        raise DataError(messages.get(response.status_code, "Банк не смог выполнить запрос."))
                    data = bytearray()
                    limit = MAX_DOCUMENT if binary else 12_000_000
                    for chunk in response.iter_content(chunk_size=65536):
                        data.extend(chunk)
                        if len(data) > limit or time.monotonic() >= deadline:
                            raise DataError("Превышен размер ответа или время ожидания банка.")
            return bytes(data) if binary else json.loads(data, parse_float=Decimal)
        except (requests.RequestException, OSError, ValueError):
            raise DataError("Не удалось получить ответ банка. Обратитесь к администратору.") from None


def number(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{20}", value):
        raise ValueError("Invalid account identifier")
    return value


def bank_day(value):
    return date.fromisoformat(value[:10])


class TBank:
    label = "Т-Бизнес"
    formats = ("pdf", "csv")

    def __init__(self, http, allowed, zone, sandbox=False):
        self.http = http
        self.allowed = allowed
        self.zone = zone
        self.base = TBANK + ("/sandbox" if sandbox else "")

    def accounts(self, today):
        payload = self.http.get(self.base + "/api/v4/bank-accounts")
        items = payload["accounts"] if isinstance(payload, dict) else payload
        result = []
        for item in items:
            if item["accountNumber"] not in self.allowed:
                continue
            balance = item.get("balance")
            result.append(Account(number(item["accountNumber"]), currency(item["currency"]),
                                  amount(balance) if balance is not None else None))
        return result

    def balances(self, accounts, today):
        if any(account.balance is None for account in accounts):
            raise DataError("Банк не вернул остатки по всем выбранным счетам.")
        return accounts

    def transactions(self, account, start, end, deadline):
        def utc(day):
            return datetime.combine(day, midnight.min, self.zone).astimezone(timezone.utc)

        params = {
            "accountNumber": account.number,
            "from": utc(start).isoformat(),
            "to": (utc(end + timedelta(days=1)) - timedelta(milliseconds=1)).isoformat(timespec="milliseconds"),
            "operationStatus": "Transaction",
            "limit": 1000,
        }
        seen = set()
        for _ in range(50):
            payload = self.http.get(self.base + "/api/v1/statement", params=params.copy(), deadline=deadline)
            for item in payload["operations"]:
                timestamp = datetime.fromisoformat(item["operationDate"].replace("Z", "+00:00"))
                if timestamp.tzinfo is None:
                    raise ValueError("Expected timestamp with timezone")
                day = timestamp.astimezone(self.zone).date()
                if not start <= day <= end:
                    continue
                direction = item["typeOfOperation"].lower()
                if direction not in {"credit", "debit"}:
                    raise ValueError("Unknown transaction direction")
                party = item.get("counterParty") or item.get("payer" if direction == "credit" else "receiver")
                if isinstance(party, dict):
                    party = party.get("name") or party.get("accountName")
                yield Transaction(day, account.currency, direction == "credit", abs(amount(item["operationAmount"])),
                                  str(party or "—"), str(item.get("payPurpose") or ""))
            cursor = payload.get("nextCursor")
            if not cursor:
                return
            if cursor in seen:
                break
            seen.add(cursor)
            params["cursor"] = cursor
        raise DataError("Банк вернул слишком много страниц или повторил курсор. Выберите более короткий период.")

    def incomes(self, accounts, start, end):
        deadline = time.monotonic() + 90
        return [row for account in accounts for row in
                activity(self.transactions(account, start, end, deadline), account, start, end)]

    def export(self, accounts, start, end, fmt):
        rows = []
        deadline = time.monotonic() + 90
        for account in accounts:
            for row in self.transactions(account, start, end, deadline):
                rows.append((account, row))
                if len(rows) > (1500 if fmt == "pdf" else 10_000):
                    raise DataError("Отчёт слишком велик. Выберите более короткий период или CSV.")
        return report(rows, start, end, fmt, self.label)


def sber_download(value):
    url = urlsplit(value)
    if url.query or url.fragment:
        raise DataError("Банк вернул неподдерживаемый адрес файла.")
    if (url.scheme, url.netloc) == ("https", "apifiles.sberbank.ru:9443"):
        if re.fullmatch(r"/MultiaccountStatements/v1/statement/download/[A-Za-z0-9._~-]+", url.path):
            return SBER_FILES + url.path
    if (url.scheme, url.netloc) in (("https", "fintech.sberbank.ru:9443"), ("", "")):
        if re.fullmatch(r"(?:/fintech/api)?/v1/statement/download/[A-Za-z0-9._~-]+", url.path):
            return SBER + url.path.removeprefix("/fintech/api")
    raise DataError("Банк вернул неподдерживаемый адрес файла.")


class Sber:
    label = "СберБизнес"
    formats = ("pdf", "1c")

    def __init__(self, http, allowed):
        self.http = http
        self.allowed = allowed

    def accounts(self, today):
        payload = self.http.get(SBER + "/v1/client-info")
        return [Account(number(row["number"]), currency(row["currencyCode"]),
                        opened=bank_day(row["openDate"]) if row.get("openDate") else date.min,
                        closed=bank_day(row["closeDate"]) if row.get("closeDate") else date.max)
                for row in payload["accounts"] if row["number"] in self.allowed]

    def summary(self, account, day, deadline):
        return self.http.get(SBER + "/v2/statement/summary",
                             {"accountNumber": account.number, "statementDate": day.isoformat()}, deadline=deadline)

    def balances(self, accounts, today):
        deadline = time.monotonic() + 90
        return [replace(account, balance=amount(self.summary(account, today, deadline)["closingBalance"]))
                for account in accounts if account.active(today)]

    def incomes(self, accounts, start, end):
        deadline = time.monotonic() + 90
        result = []
        for account in accounts:
            for day in days(start, end):
                if account.active(day):
                    payload = self.summary(account, day, deadline)
                    result.append(Income(account, day, amount(payload["creditTurnover"]),
                                         int(payload["creditTransactionsNumber"])))
        return result

    def bank_file(self, account, day, fmt, deadline):
        params = {"accountNumber": account.number, "statementDate": day.isoformat(), "format": fmt.upper()}
        endpoint = "/v1/statement/print"
        if fmt == "1c":
            params["encoding"] = "WINDOWS"
            endpoint = "/v1/statement/files"
        task = self.http.get(SBER + endpoint, params, deadline=deadline)
        task_id = str(task.get("id", "") if isinstance(task, dict) else task)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", task_id) or isinstance(task, bool):
            raise DataError("Банк не подтвердил подготовку файла.")
        while time.monotonic() < deadline:
            result = self.http.get(SBER + "/v1/statement/tasks-for-download/" + task_id, deadline=deadline)
            state = result["state"]
            if state == "EXECUTED":
                data = self.http.get(sber_download(result["url"]), binary=True, deadline=deadline)
                if data.startswith(b"PK") and is_zipfile(BytesIO(data)):
                    return data, "zip"
                if fmt == "pdf" and data.startswith(b"%PDF-"):
                    return data, "pdf"
                if fmt == "1c" and data.lstrip(b"\r\n").startswith(b"1CClientBankExchange"):
                    return data, "txt"
                raise DataError("Банк вернул файл неизвестного формата.")
            if state != "PROCESSING":
                raise DataError("Банк не сформировал файл.")
            time.sleep(max(0, min(2, deadline - time.monotonic())))
        raise DataError("Истекло время ожидания файла банка.")

    def export(self, accounts, start, end, fmt):
        jobs = [(account, day) for account in accounts for day in days(start, end) if account.active(day)]
        if not jobs:
            raise DataError("В выбранном периоде нет активных счетов.")
        if len(jobs) > 31:
            raise DataError("За раз можно выгрузить до 31 дневной выписки. Выберите меньше счетов или сократите период.")
        output = BytesIO()
        deadline = time.monotonic() + 150
        with ZipFile(output, "w", compression=ZIP_STORED) as archive:
            for index, (account, day) in enumerate(jobs, 1):
                data, extension = self.bank_file(account, day, fmt, deadline)
                if len(jobs) == 1:
                    return Document(f"statement-{day}.{extension}", data)
                if output.tell() + len(data) > MAX_DOCUMENT - 20_000:
                    raise DataError("Архив слишком велик. Выберите более короткий период.")
                archive.writestr(f"{day}-{index}-{account.number[-4:]}.{extension}", data)
        return Document("statements.zip", output.getvalue())


class Alfa:
    label = "Альфа-Бизнес"
    formats = ()

    def __init__(self, http, allowed):
        self.http = http
        self.allowed = allowed

    def accounts(self, today):
        payload = self.http.get(ALFA + "/api/v1/customer-info")
        return [Account(number(row["number"]), currency(row["currencyCode"]), amount(row["amountBalance"]))
                for row in payload["accounts"] if row["number"] in self.allowed]

    def balances(self, accounts, today):
        return accounts

    def recent(self, account, today):
        data = self.http.get(ALFA + "/api/jp/v1/statement/transactions",
                             {"accountNumber": account.number, "statementDate": today.isoformat()})
        return [
            (str(row["direction"]), amount(row["amount"]), str(row.get("paymentPurpose") or "—"))
            for row in data["transactions"][:10]
        ]


def create_provider(kind, entry, zone):
    allowed = frozenset(number(value) for value in entry["accounts"])
    if not allowed or len(allowed) > 12 or not isinstance(entry["accounts"], list):
        raise ValueError("One to twelve account numbers are required")
    if kind == "tbank":
        sandbox = entry.get("sandbox", False)
        if not isinstance(sandbox, bool):
            raise ValueError("Invalid sandbox option")
        return TBank(BankHTTP(entry["token_file"], pace=0.25), allowed, zone, sandbox)
    if kind in {"sber", "alfa"}:
        http = BankHTTP(entry["token_file"], cert=(entry["client_cert"], entry["client_key"]),
                        ca=entry["ca_bundle"], pace=0.35)
        if not http.ca or not isinstance(http.ca, str):
            raise ValueError("A CA bundle path is required")
        return (Sber if kind == "sber" else Alfa)(http, allowed)
    raise ValueError("Unknown bank adapter")
