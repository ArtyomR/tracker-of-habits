"""Маршруты календаря-теплокарты и панели дня (раздел 8.7)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..config import local_today
from ..db import get_db
from ..services import stats
from ..services.dates import SHORT_WEEKDAYS
from ..templating import templates

router = APIRouter()


# ---------------------------------------------------------------------------
# Разбор query-параметров
# ---------------------------------------------------------------------------


def _parse_month(raw: str | None) -> tuple[int, int] | None:
    """Строго разбирает `YYYY-MM`; некорректное значение — None."""
    if not raw:
        return None
    value = raw.strip()
    if len(value) != 7 or value[4] != "-":
        return None
    year_part, month_part = value[:4], value[5:]
    if not (year_part.isdigit() and month_part.isdigit()):
        return None
    year, month = int(year_part), int(month_part)
    if not (1 <= year <= 9000) or not (1 <= month <= 12):
        return None
    return year, month


def _parse_date(raw: str | None) -> date | None:
    """Строго разбирает `YYYY-MM-DD`; некорректное значение — None."""
    if not raw:
        return None
    value = raw.strip()
    if len(value) != 10 or value[4] != "-" or value[7] != "-":
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _month_key(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def _calendar_url(year: int, month: int, selected: date) -> str:
    """URL страницы календаря с выбранным днём (fallback форм и hx-push-url)."""
    return f"/calendar?month={_month_key(year, month)}&date={selected.isoformat()}"


def _month_url(year: int, month: int, selected: date) -> str:
    """URL соседнего месяца: выбранный день сохраняется, если он в этом месяце."""
    if selected.year == year and selected.month == month:
        return _calendar_url(year, month, selected)
    return f"/calendar?month={_month_key(year, month)}"


def _is_htmx(request: Request) -> bool:
    return (request.headers.get("hx-request") or "").strip().lower() == "true"


def _panel_context(
    session: Session, selected: date, year: int, month: int
) -> dict:
    """Данные для панели выбранного дня (полная страница и HTMX-фрагмент)."""
    return {
        "details": stats.day_details(session, selected),
        "selected": selected,
        "month_key": _month_key(year, month),
        "next_url": _calendar_url(year, month, selected),
    }


# ---------------------------------------------------------------------------
# Маршруты
# ---------------------------------------------------------------------------


@router.get("/calendar", response_class=HTMLResponse)
def calendar_page(
    request: Request,
    month: str | None = None,
    date_value: str | None = Query(default=None, alias="date"),
    session: Session = Depends(get_db),
):
    """Месячная теплокарта и панель выбранного дня."""
    today = local_today()
    selected = _parse_date(date_value) or today

    parsed_month = _parse_month(month)
    if parsed_month is None:
        # Без явного месяца показываем месяц выбранного дня (по умолчанию — текущий).
        parsed_month = (selected.year, selected.month)
    year, month_number = parsed_month

    calendar_data = stats.calendar_month(session, today, year, month_number)
    context = {
        "page_title": "Календарь",
        "calendar": calendar_data,
        "weekdays": SHORT_WEEKDAYS,
        "prev_month_url": _month_url(
            calendar_data["prev"]["year"], calendar_data["prev"]["month"], selected
        ),
        "next_month_url": _month_url(
            calendar_data["next"]["year"], calendar_data["next"]["month"], selected
        ),
    }
    context.update(_panel_context(session, selected, year, month_number))
    return templates.TemplateResponse(request, "calendar.html", context)


@router.get("/calendar/day", response_class=HTMLResponse)
def calendar_day(
    request: Request,
    month: str | None = None,
    date_value: str | None = Query(default=None, alias="date"),
    session: Session = Depends(get_db),
):
    """HTMX-фрагмент панели дня; без HTMX — редирект на страницу календаря."""
    today = local_today()
    selected = _parse_date(date_value) or today

    parsed_month = _parse_month(month)
    if parsed_month is None:
        parsed_month = (selected.year, selected.month)
    year, month_number = parsed_month

    if not _is_htmx(request):
        return RedirectResponse(_calendar_url(year, month_number, selected), status_code=303)

    return templates.TemplateResponse(
        request,
        "partials/calendar_panel.html",
        _panel_context(session, selected, year, month_number),
    )
