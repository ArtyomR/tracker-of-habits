"""Общие утилиты приложения."""
from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Наивный UTC-datetime (как хранится в SQLite)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def plural(n: int, one: str, few: str, many: str) -> str:
    """Русская плюрализация: 1 день / 2 дня / 5 дней."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return few
    return many


def fmt_number(value: float | int | None) -> str:
    """30.0 -> «30», 7.5 -> «7,5»."""
    if value is None:
        return ""
    value = float(value)
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.1f}".replace(".", ",")


def clamp(value: float, low: float = 0, high: float = 100) -> float:
    return max(low, min(high, value))
