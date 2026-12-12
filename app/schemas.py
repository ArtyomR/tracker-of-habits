"""Pydantic-схемы форм и валидаторы (раздел 8.4, 8.6)."""
from __future__ import annotations

import re
from datetime import time
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

HABIT_ICONS = [
    "✅", "📚", "💧", "🏃", "🧘", "📝", "🌙", "🥗",
    "🚫", "🎯", "💪", "🧹", "💻", "🎨", "🎵", "☀️",
    "🚶", "🏋️", "🍎", "💤", "🧠", "🩺", "📖", "🌿",
]
CATEGORY_ICONS = [
    "❤️", "💼", "📚", "🏃", "🥗", "🏠", "🚫", "🎨",
    "😴", "🎯", "💡", "🌿", "🧘", "💻", "🎵", "📷",
    "✈️", "🐾", "💰", "🧩",
]
HABIT_COLORS = [
    "#6366F1", "#0EA5E9", "#14B8A6", "#10B981",
    "#F59E0B", "#F97316", "#F43F5E", "#8B5CF6",
]
UNIT_SUGGESTIONS = ["страниц", "стаканов", "литров", "минут", "часов", "км", "раз"]

SCHEDULE_TYPES = ["daily", "weekdays", "times_per_week"]
GOAL_TYPES = ["binary", "numeric"]

FIELD_MESSAGES = {
    "name": "Введите название от 1 до 80 символов",
    "category_id": "Выберите категорию из списка",
    "icon": "Выберите иконку",
    "color": "Выберите цвет",
    "schedule_type": "Выберите периодичность",
    "weekdays": "Выберите хотя бы один день недели",
    "times_per_week": "Количество раз в неделю — от 1 до 7",
    "goal_type": "Выберите тип цели",
    "target_value": "Цель должна быть больше 0",
    "unit": "Укажите единицу измерения (1–20 символов)",
    "reminder_time": "Время в формате ЧЧ:ММ",
    "monthly_skip_limit": "Лимит пропусков — от 0 до 31",
}


class HabitForm(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    category_id: int | None = None
    icon: str = Field(default="✅", max_length=32)
    color: str = Field(default="#6366F1")
    schedule_type: Literal["daily", "weekdays", "times_per_week"] = "daily"
    weekdays: list[int] = Field(default_factory=list)
    times_per_week: int = Field(default=3, ge=1, le=7)
    goal_type: Literal["binary", "numeric"] = "binary"
    target_value: float | None = None
    unit: str | None = None
    reminder_time: str | None = None
    monthly_skip_limit: int = Field(default=2, ge=0, le=31)

    @field_validator("name")
    @classmethod
    def _trim_name(cls, value: str) -> str:
        return " ".join(str(value).split())

    @field_validator("icon")
    @classmethod
    def _icon(cls, value: str) -> str:
        value = (value or "").strip()
        return value or "✅"

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        value = (value or "").strip()
        if not HEX_COLOR_RE.match(value):
            raise ValueError("bad color")
        return value.upper()

    @field_validator("weekdays", mode="before")
    @classmethod
    def _weekdays(cls, value: Any) -> list[int]:
        if value is None or value == "":
            return []
        if isinstance(value, str):
            chunks = value.split(",")
        elif isinstance(value, (list, tuple, set)):
            chunks = value
        else:
            chunks = [value]
        days: set[int] = set()
        for chunk in chunks:
            chunk = str(chunk).strip()
            if chunk.isdigit() and 1 <= int(chunk) <= 7:
                days.add(int(chunk))
        return sorted(days)

    @field_validator("target_value", mode="before")
    @classmethod
    def _target(cls, value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            number = round(float(str(value).replace(",", ".")), 3)
        except (TypeError, ValueError):
            raise ValueError("bad target")
        if number < 0:
            raise ValueError("bad target")
        return number

    @field_validator("unit")
    @classmethod
    def _unit(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(str(value).split())
        return value[:20] or None

    @field_validator("reminder_time", mode="before")
    @classmethod
    def _reminder(cls, value: Any) -> str | None:
        if value is None or value == "":
            return None
        raw = str(value).strip()
        try:
            moment = time.fromisoformat(raw)
        except ValueError:
            raise ValueError("bad time")
        return moment.strftime("%H:%M")

    @property
    def weekdays_str(self) -> str | None:
        if self.schedule_type != "weekdays" or not self.weekdays:
            return None
        return ",".join(str(d) for d in self.weekdays)

    @property
    def reminder_value(self) -> time | None:
        if not self.reminder_time:
            return None
        return time.fromisoformat(self.reminder_time)


class CategoryForm(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    icon: str = Field(default="📁", max_length=32)
    color: str = Field(default="#6366F1")

    @field_validator("name")
    @classmethod
    def _trim_name(cls, value: str) -> str:
        return " ".join(str(value).split())

    @field_validator("icon")
    @classmethod
    def _icon(cls, value: str) -> str:
        value = (value or "").strip()
        return value or "📁"

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        value = (value or "").strip()
        if not HEX_COLOR_RE.match(value):
            raise ValueError("bad color")
        return value.upper()


def _collect_errors(exc: ValidationError) -> dict[str, str]:
    errors: dict[str, str] = {}
    for item in exc.errors():
        field = item["loc"][0] if item["loc"] else "__all__"
        errors[field] = FIELD_MESSAGES.get(field, "Проверьте значение поля")
    return errors


def validate_habit(data: dict[str, Any]) -> tuple[HabitForm | None, dict[str, str]]:
    try:
        form = HabitForm(**data)
    except ValidationError as exc:
        return None, _collect_errors(exc)

    errors: dict[str, str] = {}
    if form.schedule_type == "weekdays" and not form.weekdays:
        errors["weekdays"] = FIELD_MESSAGES["weekdays"]
    if form.goal_type == "numeric":
        if form.target_value is None or form.target_value <= 0:
            errors["target_value"] = FIELD_MESSAGES["target_value"]
        if not form.unit:
            errors["unit"] = FIELD_MESSAGES["unit"]
    if errors:
        return form, errors
    return form, {}


def validate_category(data: dict[str, Any]) -> tuple[CategoryForm | None, dict[str, str]]:
    try:
        return CategoryForm(**data), {}
    except ValidationError as exc:
        errors = _collect_errors(exc)
        if "name" not in errors:
            errors["name"] = "Введите название от 1 до 40 символов"
        return None, errors


def parse_float(value: Any, default: float | None = None) -> float | None:
    if value is None or str(value).strip() == "":
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def parse_date(value: Any):
    from datetime import date

    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None
