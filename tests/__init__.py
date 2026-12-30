"""Общие проверки тестовых данных и ответов FinanceBot."""


def present[Value](value: Value | None) -> Value:
    """Вернуть ожидаемое значение или явно завершить проверку."""
    if value is None:
        raise AssertionError("Ожидалось значение, получено None")
    return value
