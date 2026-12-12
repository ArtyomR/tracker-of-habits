"""Маршруты привычек (разделы 8.3–8.4)."""
from __future__ import annotations

from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import local_today
from ..db import get_db
from ..models import SHORT_WEEKDAYS, Category, Habit
from ..schemas import (
    FIELD_MESSAGES,
    HABIT_COLORS,
    HABIT_ICONS,
    UNIT_SUGGESTIONS,
    HabitForm,
    validate_habit,
)
from ..services import completions as completion_service
from ..services import schedule, streaks
from ..templating import templates
from ..utils import plural, utcnow

router = APIRouter()

TOASTS: dict[str, dict[str, str]] = {
    "created": {"kind": "success", "message": "Привычка создана"},
    "saved": {"kind": "success", "message": "Изменения сохранены"},
    "archived": {"kind": "info", "message": "Привычка в архиве"},
    "restored": {"kind": "success", "message": "Привычка возвращена"},
    "deleted": {"kind": "success", "message": "Привычка удалена"},
}

WEEKDAY_OPTIONS = [(index, label) for index, label in enumerate(SHORT_WEEKDAYS, start=1)]

LIST_URL = "/habits"


# ---------------------------------------------------------------------------
# Общие помощники
# ---------------------------------------------------------------------------


def _toast_from_query(request: Request) -> dict[str, str] | None:
    key = request.query_params.get("toast")
    if not key:
        return None
    return TOASTS.get(key)


def _safe_next(value: Any, fallback: str = LIST_URL) -> str:
    """Разрешаем только локальные пути, чтобы не уехать на чужой сайт."""
    text = str(value or "").strip()
    if text.startswith("/") and not text.startswith("//") and not text.startswith("/\\"):
        return text
    return fallback


def _with_toast(url: str, key: str) -> str:
    """Добавляет toast, убирая прежний, и корректно сохраняет query/fragment."""
    parts = urlsplit(url)
    params = [
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if name != "toast"
    ]
    params.append(("toast", key))
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment)
    )


def _current_url(request: Request) -> str:
    query = request.url.query
    return f"{request.url.path}?{query}" if query else request.url.path


def _habit_or_404(session: Session, habit_id: int) -> Habit:
    habit = session.get(Habit, habit_id)
    if habit is None:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND, detail="Привычка не найдена")
    return habit


def _categories(session: Session) -> list[Category]:
    return list(
        session.scalars(
            select(Category).order_by(Category.sort_order.asc(), Category.name.asc(), Category.id.asc())
        ).all()
    )


def _duplicate_name(session: Session, name: str, *, exclude_id: int | None = None) -> bool:
    """Дубли названий не запрещены, но подсвечиваются предупреждением.

    Сравниваем в Python: SQLite lower() не приводит кириллицу к нижнему регистру.
    """
    needle = " ".join(str(name or "").split()).casefold()
    if not needle:
        return False
    stmt = select(Habit.id, Habit.name)
    if exclude_id is not None:
        stmt = stmt.where(Habit.id != exclude_id)
    for _, existing_name in session.execute(stmt).all():
        if " ".join(str(existing_name or "").split()).casefold() == needle:
            return True
    return False


def _int_or(value: Any, default: int) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _number_input(value: float | None) -> str:
    """20.0 -> «20», 7.5 -> «7.5» (точка — формат input[type=number])."""
    if value is None:
        return ""
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return str(number)


# ---------------------------------------------------------------------------
# Список привычек
# ---------------------------------------------------------------------------


def _card_view(session: Session, habit: Habit, today, cmap) -> dict[str, Any]:
    current = streaks.current_streak(session, habit, today)
    week_done, week_target = schedule.week_progress(habit, today, cmap, until=today)
    skips_left = completion_service.skips_left(session, habit, today)

    if habit.schedule_type == "times_per_week":
        week_text = f"{week_done}/{week_target} на этой неделе"
    else:
        day_word = plural(week_target, "день", "дня", "дней")
        week_text = f"{week_done}/{week_target} {day_word} на этой неделе"

    percent = round(100 * week_done / week_target) if week_target else 0
    return {
        "habit": habit,
        "category": habit.category,
        "current_streak": current,
        "streak_label": streaks.streak_label(habit, current),
        "week_text": week_text,
        "week_percent": max(0, min(100, percent)),
        "skips_left": skips_left,
        "skips_word": plural(skips_left, "пропуск", "пропуска", "пропусков"),
    }


def _sort_habits(habits: list[Habit]) -> list[Habit]:
    active = [h for h in habits if not h.is_archived]
    archived = [h for h in habits if h.is_archived]
    active.sort(key=lambda h: (-h.created_at.timestamp(), h.name.lower(), h.id))
    archived.sort(key=lambda h: (h.name.lower(), h.id))
    return active + archived


@router.get("/habits", response_class=HTMLResponse)
def habits_list(
    request: Request,
    status: str | None = Query(default=None),
    category: str | None = Query(default=None),
    session: Session = Depends(get_db),
):
    today = local_today()
    status_filter = status if status in {"active", "archived", "all"} else "active"
    category_id = int(category) if category and str(category).isdigit() else None

    stmt = select(Habit)
    if status_filter == "active":
        stmt = stmt.where(Habit.is_archived.is_(False))
    elif status_filter == "archived":
        stmt = stmt.where(Habit.is_archived.is_(True))
    if category_id is not None:
        stmt = stmt.where(Habit.category_id == category_id)

    habits = _sort_habits(list(session.scalars(stmt).all()))

    cmap = schedule.load_completions(session, schedule.week_start(today), schedule.week_end(today))
    cards = [_card_view(session, habit, today, cmap) for habit in habits]

    return templates.TemplateResponse(
        request,
        "habits/list.html",
        {
            "page_title": "Привычки",
            "cards": cards,
            "categories": _categories(session),
            "status_filter": status_filter,
            "category_id": category_id,
            "current_url": _current_url(request),
            "toast": _toast_from_query(request),
        },
    )


# ---------------------------------------------------------------------------
# Форма создания / редактирования
# ---------------------------------------------------------------------------


def _form_defaults(habit: Habit | None = None) -> dict[str, Any]:
    if habit is None:
        return {
            "name": "",
            "category_id": "",
            "icon": HABIT_ICONS[0],
            "color": HABIT_COLORS[0],
            "schedule_type": "daily",
            "weekdays": [],
            "times_per_week": 3,
            "goal_type": "binary",
            "target_value": "",
            "unit": "",
            "reminder_time": "",
            "monthly_skip_limit": 2,
        }
    return {
        "name": habit.name,
        "category_id": str(habit.category_id) if habit.category_id is not None else "",
        "icon": habit.icon,
        "color": habit.color,
        "schedule_type": habit.schedule_type,
        "weekdays": habit.weekdays_list,
        "times_per_week": habit.times_per_week or 3,
        "goal_type": habit.goal_type,
        "target_value": _number_input(habit.target_value) if habit.is_numeric else "",
        "unit": habit.unit or "",
        "reminder_time": habit.reminder_label,
        "monthly_skip_limit": habit.monthly_skip_limit,
    }


def _alpine_payload(form: dict[str, Any], categories: list[Category]) -> dict[str, Any]:
    selected_id = str(form.get("category_id") or "")
    selected = next((c for c in categories if str(c.id) == selected_id), None)
    return {
        "name": str(form.get("name") or ""),
        "icon": str(form.get("icon") or HABIT_ICONS[0]),
        "color": str(form.get("color") or HABIT_COLORS[0]),
        "schedule": str(form.get("schedule_type") or "daily"),
        "times": _int_or(form.get("times_per_week"), 3),
        "weekdays": [str(day) for day in (form.get("weekdays") or [])],
        "goal": str(form.get("goal_type") or "binary"),
        "target": "" if form.get("target_value") in (None, "") else str(form.get("target_value")),
        "unit": str(form.get("unit") or ""),
        "reminder": bool(form.get("reminder_time")),
        "categoryText": selected.name if selected is not None else "Без категории",
    }


def _render_form(
    request: Request,
    *,
    session: Session,
    habit: Habit | None,
    form: dict[str, Any],
    errors: dict[str, str],
    next_url: str,
    duplicate_name: bool = False,
    status_code: int = 200,
):
    is_new = habit is None
    categories = _categories(session)
    title = "Новая привычка" if is_new else "Редактировать привычку"
    return templates.TemplateResponse(
        request,
        "habits/form.html",
        {
            "page_title": title,
            "habit": habit,
            "form": form,
            "errors": errors,
            "duplicate_name": duplicate_name,
            "is_new": is_new,
            "categories": categories,
            "icons": HABIT_ICONS,
            "colors": HABIT_COLORS,
            "unit_suggestions": UNIT_SUGGESTIONS,
            "weekday_options": WEEKDAY_OPTIONS,
            "next_url": next_url,
            "cancel_url": next_url,
            "alpine": _alpine_payload(form, categories),
        },
        status_code=status_code,
    )


@router.get("/habits/new", response_class=HTMLResponse)
def habit_new(request: Request, next: str | None = None, session: Session = Depends(get_db)):
    next_url = _safe_next(next)
    return _render_form(
        request,
        session=session,
        habit=None,
        form=_form_defaults(),
        errors={},
        next_url=next_url,
    )


@router.get("/habits/{habit_id}/edit", response_class=HTMLResponse)
def habit_edit(
    habit_id: int,
    request: Request,
    next: str | None = None,
    session: Session = Depends(get_db),
):
    habit = _habit_or_404(session, habit_id)
    next_url = _safe_next(next)
    return _render_form(
        request,
        session=session,
        habit=habit,
        form=_form_defaults(habit),
        errors={},
        next_url=next_url,
        duplicate_name=_duplicate_name(session, habit.name, exclude_id=habit.id),
    )


# ---------------------------------------------------------------------------
# Разбор и валидация POST-формы
# ---------------------------------------------------------------------------


def _parse_payload(payload) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """Возвращает (данные для HabitForm, введённые значения, ошибка категории)."""
    name = str(payload.get("name") or "")
    icon = str(payload.get("icon") or "").strip() or HABIT_ICONS[0]
    color = str(payload.get("color") or "").strip() or HABIT_COLORS[0]

    schedule_type = str(payload.get("schedule_type") or "daily")
    if schedule_type not in {"daily", "weekdays", "times_per_week"}:
        schedule_type = "daily"

    weekdays: list[int] = []
    if schedule_type == "weekdays":
        days: set[int] = set()
        for value in payload.getlist("weekdays"):
            text = str(value).strip()
            if text.isdigit() and 1 <= int(text) <= 7:
                days.add(int(text))
        weekdays = sorted(days)

    times_raw: Any = payload.get("times_per_week") if schedule_type == "times_per_week" else 3
    if times_raw in (None, ""):
        times_raw = 3

    goal_type = str(payload.get("goal_type") or "binary")
    if goal_type not in {"binary", "numeric"}:
        goal_type = "binary"

    target_raw: Any = None
    unit_raw = ""
    if goal_type == "numeric":
        raw_target = payload.get("target_value")
        target_raw = str(raw_target).strip().replace(",", ".") if raw_target is not None else None
        if target_raw == "":
            target_raw = None
        unit_raw = " ".join(str(payload.get("unit") or "").split())

    reminder_enabled = str(payload.get("reminder_enabled") or "") not in {"", "0"}
    reminder_raw: Any = None
    if reminder_enabled:
        raw_reminder = payload.get("reminder_time")
        reminder_raw = str(raw_reminder).strip() if raw_reminder is not None else None
        if reminder_raw == "":
            reminder_raw = None

    skip_raw: Any = payload.get("monthly_skip_limit")
    if skip_raw in (None, ""):
        skip_raw = 2

    category_raw = str(payload.get("category_id") or "").strip()
    category_id: int | None = None
    category_invalid = False
    if category_raw:
        try:
            category_id = int(category_raw)
        except ValueError:
            category_invalid = True

    raw = {
        "name": name,
        "category_id": category_id,
        "icon": icon,
        "color": color,
        "schedule_type": schedule_type,
        "weekdays": weekdays,
        "times_per_week": times_raw,
        "goal_type": goal_type,
        "target_value": target_raw,
        "unit": unit_raw or None,
        "reminder_time": reminder_raw,
        "monthly_skip_limit": skip_raw,
    }
    entered = {
        "name": name,
        "category_id": category_raw,
        "icon": icon,
        "color": color,
        "schedule_type": schedule_type,
        "weekdays": weekdays,
        "times_per_week": times_raw,
        "goal_type": goal_type,
        "target_value": target_raw or "",
        "unit": unit_raw,
        "reminder_time": reminder_raw or "",
        "monthly_skip_limit": skip_raw,
    }
    return raw, entered, category_invalid


def _validate_payload(
    session: Session, payload, *, exclude_id: int | None = None
) -> tuple[HabitForm | None, dict[str, str], dict[str, Any], bool]:
    raw, entered, category_invalid = _parse_payload(payload)
    form, errors = validate_habit(raw)

    category_id = raw.get("category_id")
    if category_invalid or (
        category_id is not None and session.get(Category, category_id) is None
    ):
        errors["category_id"] = FIELD_MESSAGES["category_id"]

    if form is not None and not form.name.strip():
        errors["name"] = FIELD_MESSAGES["name"]

    if len(str(entered.get("unit") or "")) > 20:
        errors["unit"] = FIELD_MESSAGES["unit"]

    duplicate = _duplicate_name(session, entered.get("name", ""), exclude_id=exclude_id)
    return form, errors, entered, duplicate


def _apply_form(habit: Habit, form: HabitForm) -> None:
    habit.name = form.name
    habit.category_id = form.category_id
    habit.icon = form.icon
    habit.color = form.color
    habit.schedule_type = form.schedule_type
    habit.weekdays = form.weekdays_str
    habit.times_per_week = form.times_per_week if form.schedule_type == "times_per_week" else None
    habit.goal_type = form.goal_type
    habit.target_value = form.target_value if form.goal_type == "numeric" else None
    habit.unit = form.unit if form.goal_type == "numeric" else None
    habit.reminder_time = form.reminder_value
    habit.monthly_skip_limit = form.monthly_skip_limit


@router.post("/habits")
async def habit_create(request: Request, session: Session = Depends(get_db)):
    payload = await request.form()
    next_url = _safe_next(payload.get("next"))
    form, errors, entered, duplicate = _validate_payload(session, payload)

    if form is None or errors:
        return _render_form(
            request,
            session=session,
            habit=None,
            form=entered,
            errors=errors,
            next_url=next_url,
            duplicate_name=duplicate,
            status_code=422,
        )

    habit = Habit()
    _apply_form(habit, form)
    session.add(habit)
    session.commit()

    if schedule.is_scheduled_day(habit, local_today()):
        return RedirectResponse(_with_toast("/today", "created"), status_code=303)
    return RedirectResponse(_with_toast("/habits", "created"), status_code=303)


@router.post("/habits/{habit_id}")
async def habit_update(habit_id: int, request: Request, session: Session = Depends(get_db)):
    habit = _habit_or_404(session, habit_id)
    payload = await request.form()
    next_url = _safe_next(payload.get("next"))
    form, errors, entered, duplicate = _validate_payload(
        session, payload, exclude_id=habit.id
    )

    if form is None or errors:
        return _render_form(
            request,
            session=session,
            habit=habit,
            form=entered,
            errors=errors,
            next_url=next_url,
            duplicate_name=duplicate,
            status_code=422,
        )

    _apply_form(habit, form)
    session.add(habit)
    session.commit()
    return RedirectResponse(_with_toast(next_url, "saved"), status_code=303)


# ---------------------------------------------------------------------------
# Архив и удаление
# ---------------------------------------------------------------------------


@router.post("/habits/{habit_id}/archive")
async def habit_archive(habit_id: int, request: Request, session: Session = Depends(get_db)):
    habit = _habit_or_404(session, habit_id)
    payload = await request.form()
    next_url = _safe_next(payload.get("next"))
    habit.is_archived = True
    habit.archived_at = utcnow()
    session.add(habit)
    session.commit()
    return RedirectResponse(_with_toast(next_url, "archived"), status_code=303)


@router.post("/habits/{habit_id}/unarchive")
async def habit_unarchive(habit_id: int, request: Request, session: Session = Depends(get_db)):
    habit = _habit_or_404(session, habit_id)
    payload = await request.form()
    next_url = _safe_next(payload.get("next"))
    habit.is_archived = False
    habit.archived_at = None
    session.add(habit)
    session.commit()
    return RedirectResponse(_with_toast(next_url, "restored"), status_code=303)


@router.post("/habits/{habit_id}/delete")
async def habit_delete(habit_id: int, request: Request, session: Session = Depends(get_db)):
    habit = _habit_or_404(session, habit_id)
    payload = await request.form()
    next_url = _safe_next(payload.get("next"))
    session.delete(habit)
    session.commit()
    return RedirectResponse(_with_toast(next_url, "deleted"), status_code=303)
