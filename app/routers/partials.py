"""HTMX-фрагменты и fallback-обработчики отметок (разделы 8.2, 8.7, 9.2–9.3)."""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..config import local_now, local_today
from ..db import get_db
from ..models import Habit
from ..schemas import parse_date, parse_float
from ..services import completions as completion_service
from ..services import schedule, stats
from ..templating import templates
from .today import build_day_state, build_habit_row

router = APIRouter()

_VALID_VIEWS = {"today", "calendar", "day", "habits"}


def _is_htmx(request: Request) -> bool:
    return (request.headers.get("HX-Request") or "").strip().lower() == "true"


def _safe_next(value: str | None) -> str | None:
    """Разрешает только локальные пути, чтобы не открыть внешний редирект."""
    if not value:
        return None
    value = value.strip()
    if not value.startswith("/"):
        return None
    if value.startswith("//") or "\\" in value:
        return None
    return value


def _normalize_view(value: str | None) -> str:
    view = (value or "today").strip().lower()
    return view if view in _VALID_VIEWS else "today"


def _redirect_target(*, view: str, day: date, next_url: str | None = None) -> str:
    safe = _safe_next(next_url)
    if safe:
        return safe
    if view in {"calendar", "day"}:
        return f"/calendar?date={day.isoformat()}"
    if view == "habits":
        return "/habits"
    return f"/today?date={day.isoformat()}"


def _parse_day_or_400(raw: str) -> date:
    day = parse_date(raw)
    if day is None or not str(raw).strip():
        raise HTTPException(status_code=400, detail="Некорректная дата")
    return day


def _get_habit_or_404(session: Session, habit_id: int) -> Habit:
    habit = session.get(Habit, habit_id)
    if habit is None or habit.is_archived:
        # Архивная/несуществующая привычка не должна тихо приниматься.
        raise HTTPException(status_code=404, detail="Привычка не найдена")
    return habit


def _toast(kind: str, message: str) -> dict[str, str]:
    return {"kind": kind, "message": message}


def _build_row_context(
    session: Session,
    habit: Habit,
    day: date,
    *,
    view: str,
    next_url: str | None = None,
) -> dict[str, Any]:
    """Контекст одной строки привычки для HTMX-ответа."""
    week_cmap = None
    if habit.schedule_type == "times_per_week":
        week_cmap = schedule.load_completions(
            session,
            schedule.week_start(day),
            schedule.week_end(day),
            [habit.id],
        )
    completion = completion_service.get_completion(session, habit.id, day)
    row = build_habit_row(session, habit, day, completion=completion, cmap=week_cmap)
    return {
        "row": row,
        "habit": habit,
        "selected_day": day,
        "view": view,
        "current_url": _redirect_target(view=view, day=day, next_url=next_url),
    }


def _build_oob_context(
    session: Session,
    day: date,
    *,
    view: str,
    next_url: str | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    """Общее состояние дня + флаги OOB-блоков для HTMX-ответа."""
    today = local_today()
    state = build_day_state(
        session,
        day,
        today,
        include_insights=(view == "today"),
    )

    state["view"] = view
    state["current_url"] = _redirect_target(view=view, day=day, next_url=next_url)
    state["toast"] = _toast("error", error) if error else None

    # Блоки есть на странице «Сегодня»; для календаря обновляем панель дня.
    state["oob_day_progress"] = True
    state["oob_insights"] = view == "today" and day == today
    state["oob_benefits"] = view == "today"
    state["include_calendar_panel"] = view in {"calendar", "day"}

    if state["include_calendar_panel"]:
        state["calendar_details"] = stats.day_details(session, day)
        state["calendar_month_key"] = day.strftime("%Y-%m")

    return state


def _render_completion_response(
    request: Request,
    session: Session,
    habit: Habit,
    day: date,
    *,
    view: str,
    next_url: str | None = None,
    error: str | None = None,
) -> HTMLResponse:
    context = _build_oob_context(
        session,
        day,
        view=view,
        next_url=next_url,
        error=error,
    )
    context.update(
        _build_row_context(session, habit, day, view=view, next_url=next_url)
    )
    context["view"] = view
    return templates.TemplateResponse(
        request,
        "partials/completion_response.html",
        context,
    )


def _handle_action(
    request: Request,
    session: Session,
    *,
    habit_id: int,
    date_raw: str,
    view_raw: str,
    next_url: str | None,
    action: str,
    value_raw: str | None = None,
):
    view = _normalize_view(view_raw)
    day = _parse_day_or_400(date_raw)
    habit = _get_habit_or_404(session, habit_id)

    # Будущие даты нельзя править ни в каком виде. Обычная форма возвращает
    # пользователя на «Сегодня», HTMX получает строку и безопасный тост.
    if day > local_today():
        if _is_htmx(request):
            return _render_completion_response(
                request,
                session,
                habit,
                day,
                view=view,
                next_url=next_url,
                error="Нельзя отмечать будущие дни",
            )
        return RedirectResponse(url="/today", status_code=303)

    error: str | None = None
    try:
        completion_service.validate_day(habit, day)
        if action == "toggle":
            completion_service.toggle_binary(session, habit, day)
        elif action == "value":
            parsed = parse_float(value_raw)
            if parsed is None or parsed <= 0:
                completion_service.clear_completion(session, habit.id, day)
            else:
                completion_service.set_numeric(session, habit, day, parsed)
        elif action == "skip":
            _, error = completion_service.toggle_skip(session, habit, day)
        else:
            raise HTTPException(status_code=400, detail="Неизвестное действие")
    except ValueError as exc:
        # Например, дата раньше создания привычки. Не роняем HTMX-страницу:
        # возвращаем актуальную строку и OOB-тост с ошибкой.
        if _is_htmx(request):
            return _render_completion_response(
                request,
                session,
                habit,
                day,
                view=view,
                next_url=next_url,
                error=str(exc),
            )
        return RedirectResponse(
            url=_redirect_target(view=view, day=day, next_url=next_url),
            status_code=303,
        )

    if _is_htmx(request):
        return _render_completion_response(
            request,
            session,
            habit,
            day,
            view=view,
            next_url=next_url,
            error=error,
        )

    target = _redirect_target(view=view, day=day, next_url=next_url)
    # Для пропуска с исчерпанным лимитом даём безопасный toast в URL.
    if error and view == "today" and target.startswith("/today"):
        sep = "&" if "?" in target else "?"
        target = f"{target}{sep}toast=skip-limit"
    return RedirectResponse(url=target, status_code=303)


@router.post("/completions/toggle", response_class=HTMLResponse)
def completion_toggle(
    request: Request,
    habit_id: int = Form(...),
    date: str = Form(...),
    view: str = Form("today"),
    next: str | None = Form(default=None),
    session: Session = Depends(get_db),
):
    return _handle_action(
        request,
        session,
        habit_id=habit_id,
        date_raw=date,
        view_raw=view,
        next_url=next,
        action="toggle",
    )


@router.post("/completions/value", response_class=HTMLResponse)
def completion_value(
    request: Request,
    habit_id: int = Form(...),
    date: str = Form(...),
    value: str | None = Form(default=None),
    view: str = Form("today"),
    next: str | None = Form(default=None),
    session: Session = Depends(get_db),
):
    return _handle_action(
        request,
        session,
        habit_id=habit_id,
        date_raw=date,
        view_raw=view,
        next_url=next,
        action="value",
        value_raw=value,
    )


@router.post("/completions/skip", response_class=HTMLResponse)
def completion_skip(
    request: Request,
    habit_id: int = Form(...),
    date: str = Form(...),
    view: str = Form("today"),
    next: str | None = Form(default=None),
    session: Session = Depends(get_db),
):
    return _handle_action(
        request,
        session,
        habit_id=habit_id,
        date_raw=date,
        view_raw=view,
        next_url=next,
        action="skip",
    )
