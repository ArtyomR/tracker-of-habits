"""Маршруты статистики (разделы 8.8–8.9)."""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from ..config import local_today
from ..db import get_db
from ..models import Category, Habit
from ..services import dates as date_labels
from ..services import stats
from ..templating import templates

router = APIRouter()

PERIODS = (7, 15, 30)
VIEWS = ("days", "weeks")


def _normalize_period(value: int | None) -> int:
    return value if value in PERIODS else 7


def _normalize_view(value: str | None) -> str:
    return value if value in VIEWS else "days"


def _habit_chart(data: dict[str, Any], habit: Habit) -> dict[str, Any]:
    """Готовит данные для Chart.js по дням и неделям."""
    day_rows = data["days"]
    labels = [f"{row['date'].day}.{row['date'].month:02d}" for row in day_rows]
    statuses = [row["status"] for row in day_rows]
    values = [row["value"] for row in day_rows]

    return {
        "days": {
            "labels": labels,
            "statuses": statuses,
            "values": values,
            "target": habit.target_value,
        },
        "weeks": {
            "labels": [row["label"] for row in data["weeks"]],
            "done": [row["done"] for row in data["weeks"]],
            "expected": [row["expected"] for row in data["weeks"]],
        },
    }


@router.get("/stats/habits/{habit_id}", response_class=HTMLResponse)
def habit_stats_page(
    request: Request,
    habit_id: int,
    period: int | None = Query(default=None),
    view: str | None = Query(default=None),
    session: Session = Depends(get_db),
):
    habit = session.get(Habit, habit_id)
    if habit is None:
        raise HTTPException(status_code=404, detail="Привычка не найдена")

    today = local_today()
    days = _normalize_period(period)
    active_view = _normalize_view(view)

    data = stats.habit_stats(session, habit, today, days)
    category = (
        session.get(Category, habit.category_id) if habit.category_id is not None else None
    )

    current_path = f"/stats/habits/{habit.id}"
    context = {
        "page_title": f"Статистика · {habit.name}",
        "habit": habit,
        "category": category,
        "period": days,
        "periods": PERIODS,
        "active_view": active_view,
        "today": today,
        "stats": data,
        "chart": _habit_chart(data, habit),
        "period_urls": {
            value: f"{current_path}?period={value}&view={active_view}" for value in PERIODS
        },
        "view_urls": {
            value: f"{current_path}?period={days}&view={value}" for value in VIEWS
        },
        "edit_url": f"/habits/{habit.id}/edit?next={current_path}",
        "back_url": "/stats",
    }
    return templates.TemplateResponse(request, "stats/habit.html", context)


def _heatmap_level(count: int, max_count: int) -> int:
    """Уровень заливки 0..4 для теплокарты 90 дней."""
    if count <= 0 or max_count <= 0:
        return 0
    ratio = count / max_count
    if ratio <= 0.25:
        return 1
    if ratio <= 0.5:
        return 2
    if ratio <= 0.75:
        return 3
    return 4


@router.get("/stats", response_class=HTMLResponse)
def overall_stats_page(request: Request, session: Session = Depends(get_db)):
    today = local_today()
    data = stats.overall_stats(session, today)

    heatmap = data["heatmap_90"]
    max_count = max((cell["count"] for cell in heatmap), default=0)
    heatmap_cells = [
        {**cell, "level": _heatmap_level(cell["count"], max_count)} for cell in heatmap
    ]

    best_month_date = None
    if data["best_month"] is not None:
        best_month_date = date(data["best_month"]["year"], data["best_month"]["month"], 1)

    best_week_label = None
    if data["best_week"] is not None:
        best_week_label = date_labels.week_range_label(
            data["best_week"]["start"], data["best_week"]["end"]
        )

    context = {
        "page_title": "Статистика",
        "today": today,
        "stats": data,
        "heatmap_cells": heatmap_cells,
        "best_month_date": best_month_date,
        "best_week_label": best_week_label,
        "activity_labels": [
            f"{cell['week_start'].day}.{cell['week_start'].month:02d}"
            for cell in data["activity_12w"]
        ],
        "activity_counts": [cell["count"] for cell in data["activity_12w"]],
        "weekday_labels": date_labels.SHORT_WEEKDAYS,
        "weekday_counts": data["weekday_dist"],
        "category_labels": [row["name"] for row in data["category_donut"]],
        "category_counts": [row["count"] for row in data["category_donut"]],
        "category_colors": [row["color"] for row in data["category_donut"]],
    }
    return templates.TemplateResponse(request, "stats/overall.html", context)
