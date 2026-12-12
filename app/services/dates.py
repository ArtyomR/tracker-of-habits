"""Русские даты, приветствия и подписи периодов."""
from __future__ import annotations

from datetime import date, datetime

from ..utils import plural

MONTHS_GENITIVE = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]
MONTHS_NOMINATIVE = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]
WEEKDAYS = [
    "Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье",
]
SHORT_WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def format_date_ru(day: date) -> str:
    """Суббота, 12 декабря 2026"""
    return f"{WEEKDAYS[day.weekday()]}, {day.day} {MONTHS_GENITIVE[day.month - 1]} {day.year}"


def format_short_date(day: date) -> str:
    """12 декабря"""
    return f"{day.day} {MONTHS_GENITIVE[day.month - 1]}"


def format_month_ru(day: date) -> str:
    """Декабрь 2026"""
    return f"{MONTHS_NOMINATIVE[day.month - 1]} {day.year}"


def format_month_genitive(day: date) -> str:
    """декабря (для подписи «За декабрь» используем именительный)"""
    return MONTHS_NOMINATIVE[day.month - 1]


def greeting(moment: datetime) -> str:
    hour = moment.hour
    if 5 <= hour <= 11:
        return "Доброе утро!"
    if 12 <= hour <= 17:
        return "Добрый день!"
    if 18 <= hour <= 22:
        return "Добрый вечер!"
    return "Доброй ночи!"


def weekday_short(index: int) -> str:
    """1 = Пн … 7 = Вс."""
    return SHORT_WEEKDAYS[(index - 1) % 7]


def habit_word(n: int) -> str:
    return plural(n, "привычка", "привычки", "привычек")


def day_word(n: int) -> str:
    return plural(n, "день", "дня", "дней")


def week_word(n: int) -> str:
    return plural(n, "неделя", "недели", "недель")


def week_range_label(start: date, end: date) -> str:
    """1–7 декабря"""
    if start.month == end.month:
        return f"{start.day}–{end.day} {MONTHS_GENITIVE[start.month - 1]}"
    if start.year == end.year:
        return f"{start.day} {MONTHS_GENITIVE[start.month - 1]} – {end.day} {MONTHS_GENITIVE[end.month - 1]}"
    return (
        f"{start.day} {MONTHS_GENITIVE[start.month - 1]} {start.year} – "
        f"{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"
    )
