"""Экран «Сегодня»: приветствие, прогресс и привычки на дату (раздел 8.2)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import local_now, local_today
from ..db import get_db
from ..models import Category, Completion, Habit
from ..services import completions as completion_service
from ..services import dates as date_labels
from ..services import schedule, stats, streaks
from ..templating import templates

router = APIRouter()

# Безопасные предустановленные сообщения: в query-параметре храним только ключ.
TOASTS: dict[str, dict[str, str]] = {
    "created": {"kind": "success", "message": "Привычка создана."},
    "saved": {"kind": "success", "message": "Изменения сохранены."},
    "skip-limit": {"kind": "error", "message": "Лимит пропусков исчерпан."},
}


def safe_toast(key: str | None) -> dict[str, str] | None:
    """Возвращает тост только из белого списка, никогда не эхо пользовательского текста."""
    if not key:
        return None
    return TOASTS.get(key)


def parse_day(value: str | None) -> date | None:
    """Строго разбирает `YYYY-MM-DD`; пустая строка — None."""
    if not value:
        return None
    raw = value.strip()
    if len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _group_name(category: Category | None) -> str:
    return category.name if category is not None else "Без категории"


def _group_icon(category: Category | None) -> str:
    return category.icon if category is not None else "📁"


def _group_color(category: Category | None) -> str:
    return category.color if category is not None else "#9CA3AF"


def build_habit_row(
    session: Session,
    habit: Habit,
    day: date,
    completion: Completion | None = None,
    cmap: dict[tuple[int, date], Completion] | None = None,
) -> dict[str, Any]:
    """Собирает данные строки привычки для today/calendar/day partials."""
    if completion is None:
        completion = completion_service.get_completion(session, habit.id, day)

    status = completion.status if completion else None
    is_done = status == "done"
    is_partial = status == "partial"
    is_skipped = status == "skipped"
    value = completion.value if completion else None

    current = streaks.current_streak(session, habit, day)
    streak_text = streaks.streak_label(habit, current)

    week_done = 0
    week_target = 0
    if habit.schedule_type == "times_per_week":
        if cmap is None:
            cmap = schedule.load_completions(
                session,
                schedule.week_start(day),
                schedule.week_end(day),
                [habit.id],
            )
        week_done, week_target = schedule.week_progress(habit, day, cmap, until=day)

    skips_left = completion_service.skips_left(session, habit, day)

    return {
        "habit": habit,
        "completion": completion,
        "status": status,
        "done": is_done,
        "partial": is_partial,
        "skipped": is_skipped,
        "value": value,
        "target": habit.target_value,
        "streak_text": streak_text,
        "current_streak": current,
        "unit": habit.unit or "",
        "week_done": week_done,
        "week_target": week_target,
        "skips_left": skips_left,
        "skips_word": date_labels.plural(skips_left, "пропуск", "пропуска", "пропусков"),
        "can_skip": completion_service.can_skip(session, habit, day),
    }


def build_day_groups(
    session: Session,
    day: date,
    habits: list[Habit],
) -> list[dict[str, Any]]:
    """Группирует привычки дня по категориям и строит row-данные."""
    if not habits:
        return []

    habit_ids = [h.id for h in habits]
    day_cmap = schedule.load_completions(session, day, day, habit_ids)

    # Для weekly-недельного прогресса грузим неделю одним запросом.
    needs_week = any(h.schedule_type == "times_per_week" for h in habits)
    week_cmap = (
        schedule.load_completions(
            session,
            schedule.week_start(day),
            schedule.week_end(day),
            habit_ids,
        )
        if needs_week
        else {}
    )

    cat_ids = {h.category_id for h in habits if h.category_id is not None}
    categories: dict[int, Category] = {}
    if cat_ids:
        categories = {
            c.id: c
            for c in session.scalars(select(Category).where(Category.id.in_(cat_ids))).all()
        }

    grouped: dict[tuple[int, str], dict[str, Any]] = {}
    order: list[tuple[int, str]] = []
    for habit in habits:
        category = categories.get(habit.category_id) if habit.category_id else None
        key = (0 if category else 1, category.name.lower() if category else "без категории")
        if key not in grouped:
            grouped[key] = {
                "category": category,
                "name": _group_name(category),
                "icon": _group_icon(category),
                "color": _group_color(category),
                "rows": [],
            }
            order.append(key)
        completion = day_cmap.get((habit.id, day))
        grouped[key]["rows"].append(
            build_habit_row(session, habit, day, completion, week_cmap)
        )

    # Стабильный порядок: категории по имени, «Без категории» в конце.
    order.sort(key=lambda k: (k[0], k[1]))
    return [grouped[k] for k in order]


def build_day_state(
    session: Session,
    day: date,
    today: date,
    *,
    include_insights: bool = True,
) -> dict[str, Any]:
    """Общее состояние дня: используется и страницей, и HTMX-ответами."""
    now = local_now()
    is_today = day == today
    is_past = day < today

    habits = schedule.habits_for_day(session, day)
    groups = build_day_groups(session, day, habits)
    done, expected = stats.day_progress(session, day)
    percent = round(100 * done / expected) if expected else 0

    insights: list[dict[str, str]] = []
    if include_insights and is_today:
        insights = stats.better_than_yesterday(session, today, now)
        # Блок «Лучше, чем вчера» показываем только когда есть с чем сравнивать.
        if expected == 0:
            _, yesterday_expected = stats.day_progress(session, day - timedelta(days=1))
            if yesterday_expected == 0:
                insights = []

    # «Польза» — всегда за текущий календарный месяц по сегодняшний день.
    benefit_cards = stats.useful_cards(session, today)

    active_exists = session.scalar(
        select(Habit.id).where(Habit.is_archived.is_(False)).limit(1)
    )
    all_done = expected > 0 and done >= expected
    no_habits_at_all = active_exists is None
    no_habits_for_day = (not no_habits_at_all) and len(habits) == 0

    return {
        "today": today,
        "selected_day": day,
        "is_today": is_today,
        "is_past": is_past,
        "groups": groups,
        "done": done,
        "expected": expected,
        "percent": percent,
        "all_done": all_done,
        "no_habits_at_all": no_habits_at_all,
        "no_habits_for_day": no_habits_for_day,
        "insights": insights,
        "benefit_cards": benefit_cards,
        "current_url": "/today" if is_today else f"/today?date={day.isoformat()}",
    }


def get_today_context(
    session: Session,
    day: date,
    today: date,
    *,
    toast: dict[str, str] | None = None,
) -> dict[str, Any]:
    now = local_now()
    state = build_day_state(session, day, today, include_insights=True)

    prev_day = day - timedelta(days=1)
    next_day = day + timedelta(days=1)
    can_go_next = next_day <= today

    return {
        "page_title": "Сегодня",
        "greeting_text": date_labels.greeting(now),
        "date_label": date_labels.format_date_ru(day),
        "prev_url": f"/today?date={prev_day.isoformat()}",
        "next_url": f"/today?date={next_day.isoformat()}" if can_go_next else None,
        "today_url": "/today",
        "toast": toast,
        **state,
    }


@router.get("/today", response_class=HTMLResponse)
def today_page(
    request: Request,
    date: str | None = Query(default=None),
    toast: str | None = Query(default=None),
    session: Session = Depends(get_db),
):
    today = local_today()

    if date is not None and date.strip() != "":
        day = parse_day(date)
        if day is None or day > today:
            return RedirectResponse(url="/today", status_code=303)
    else:
        day = today

    context = get_today_context(session, day, today, toast=safe_toast(toast))
    return templates.TemplateResponse(request, "today.html", context)
