"""Маршруты категорий (разделы 8.5–8.6)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Category, Habit
from ..schemas import CATEGORY_ICONS, HABIT_COLORS, validate_category
from ..templating import templates
from ..utils import plural

router = APIRouter()

TOASTS = {
    "created": {"kind": "success", "message": "Категория создана"},
    "saved": {"kind": "success", "message": "Изменения сохранены"},
}


def _safe_next(value: str | None) -> str:
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return "/categories"


def _toast_from_query(request: Request) -> dict[str, str] | None:
    key = request.query_params.get("toast")
    if not key:
        return None
    return TOASTS.get(key)


def _category_or_404(session: Session, category_id: int) -> Category:
    category = session.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Категория не найдена")
    return category


def _name_exists(session: Session, name: str, *, exclude_id: int | None = None) -> bool:
    # Сравнение в Python: SQLite lower() не поддерживает кириллицу.
    needle = name.casefold()
    stmt = select(Category.id, Category.name)
    if exclude_id is not None:
        stmt = stmt.where(Category.id != exclude_id)
    for _, existing_name in session.execute(stmt).all():
        if (existing_name or "").casefold() == needle:
            return True
    return False


def _form_defaults(category: Category | None = None) -> dict[str, Any]:
    if category is None:
        return {"name": "", "icon": CATEGORY_ICONS[0], "color": HABIT_COLORS[0]}
    return {"name": category.name, "icon": category.icon, "color": category.color}


def _render_form(
    request: Request,
    *,
    category: Category | None,
    form: dict[str, Any],
    errors: dict[str, str],
    next_url: str,
    status_code: int = 200,
):
    is_new = category is None
    return templates.TemplateResponse(
        request,
        "categories/form.html",
        {
            "page_title": "Новая категория" if is_new else "Редактировать категорию",
            "category": category,
            "form": form,
            "errors": errors,
            "icons": CATEGORY_ICONS,
            "colors": HABIT_COLORS,
            "is_new": is_new,
            "next_url": next_url,
            "cancel_url": next_url,
        },
        status_code=status_code,
    )


@router.get("/categories", response_class=HTMLResponse)
def categories_list(request: Request, session: Session = Depends(get_db)):
    rows = session.execute(
        select(Category, func.count(Habit.id))
        .outerjoin(Habit, (Habit.category_id == Category.id) & (Habit.is_archived.is_(False)))
        .group_by(Category.id)
        .order_by(Category.sort_order.asc(), Category.name.asc(), Category.id.asc())
    ).all()
    items = [
        {
            "category": category,
            "active_habits": int(active_habits or 0),
            "habits_label": plural(int(active_habits or 0), "привычка", "привычки", "привычек"),
        }
        for category, active_habits in rows
    ]
    return templates.TemplateResponse(
        request,
        "categories/list.html",
        {
            "page_title": "Категории",
            "items": items,
            "toast": _toast_from_query(request),
        },
    )


@router.get("/categories/new", response_class=HTMLResponse)
def category_new(request: Request, next: str | None = None):
    next_url = _safe_next(next)
    return _render_form(
        request,
        category=None,
        form=_form_defaults(None),
        errors={},
        next_url=next_url,
    )


@router.get("/categories/{category_id}/edit", response_class=HTMLResponse)
def category_edit(
    category_id: int,
    request: Request,
    session: Session = Depends(get_db),
    next: str | None = None,
):
    category = _category_or_404(session, category_id)
    next_url = _safe_next(next)
    return _render_form(
        request,
        category=category,
        form=_form_defaults(category),
        errors={},
        next_url=next_url,
    )


@router.post("/categories")
async def category_create(request: Request, session: Session = Depends(get_db)):
    payload = await request.form()
    next_url = _safe_next(payload.get("next"))
    raw = {
        "name": payload.get("name", ""),
        "icon": payload.get("icon", CATEGORY_ICONS[0]),
        "color": payload.get("color", HABIT_COLORS[0]),
    }
    form, errors = validate_category(raw)
    entered = {
        "name": str(raw["name"] or "").strip(),
        "icon": str(raw["icon"] or CATEGORY_ICONS[0]).strip() or CATEGORY_ICONS[0],
        "color": str(raw["color"] or HABIT_COLORS[0]).strip() or HABIT_COLORS[0],
    }
    if form and _name_exists(session, form.name):
        errors["name"] = "Категория с таким названием уже есть"
    if errors:
        return _render_form(
            request,
            category=None,
            form=entered,
            errors=errors,
            next_url=next_url,
            status_code=422,
        )
    assert form is not None
    category = Category(
        name=form.name,
        icon=form.icon,
        color=form.color,
        sort_order=0,
        is_default=False,
    )
    session.add(category)
    session.commit()
    return RedirectResponse(url="/categories?toast=created", status_code=303)


@router.post("/categories/{category_id}")
async def category_update(category_id: int, request: Request, session: Session = Depends(get_db)):
    category = _category_or_404(session, category_id)
    payload = await request.form()
    next_url = _safe_next(payload.get("next"))
    raw = {
        "name": payload.get("name", ""),
        "icon": payload.get("icon", category.icon),
        "color": payload.get("color", category.color),
    }
    form, errors = validate_category(raw)
    entered = {
        "name": str(raw["name"] or "").strip(),
        "icon": str(raw["icon"] or category.icon).strip() or category.icon,
        "color": str(raw["color"] or category.color).strip() or category.color,
    }
    if form and _name_exists(session, form.name, exclude_id=category.id):
        errors["name"] = "Категория с таким названием уже есть"
    if errors:
        return _render_form(
            request,
            category=category,
            form=entered,
            errors=errors,
            next_url=next_url,
            status_code=422,
        )
    assert form is not None
    category.name = form.name
    category.icon = form.icon
    category.color = form.color
    session.add(category)
    session.commit()
    return RedirectResponse(url="/categories?toast=saved", status_code=303)
