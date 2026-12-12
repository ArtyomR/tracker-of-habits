"""Общий объект Jinja2 с русскими фильтрами и глобальными переменными."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

from .config import BASE_DIR, local_now, local_today, settings
from .services.dates import (
    format_date_ru,
    format_month_ru,
    format_short_date,
    greeting,
    habit_word,
)
from .utils import fmt_number, plural

templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))

templates.env.filters["ru_date"] = format_date_ru
templates.env.filters["ru_month"] = format_month_ru
templates.env.filters["ru_short_date"] = format_short_date
templates.env.filters["num"] = fmt_number
templates.env.filters["plural"] = lambda n, one, few, many: plural(int(n or 0), one, few, many)
templates.env.globals.update(
    app_title=settings.title,
    app_env=settings.app_env,
    base_url=settings.base_url,
    today=local_today,
    now=local_now,
    greeting=greeting,
    habit_word=habit_word,
    fmt_number=fmt_number,
    plural=plural,
    current_year=local_today().year,
)
