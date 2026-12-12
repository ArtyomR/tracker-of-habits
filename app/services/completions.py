"""Отметки, значения и пропуски (разделы 9.2–9.3)."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import local_today
from ..models import Completion, Habit
from .schedule import habit_created_date

SKIP_LIMIT_MESSAGE = "Лимит пропусков исчерпан"


def month_bounds(day: date) -> tuple[date, date]:
    start = day.replace(day=1)
    if start.month == 12:
        nxt = start.replace(year=start.year + 1, month=1)
    else:
        nxt = start.replace(month=start.month + 1)
    return start, nxt - timedelta(days=1)


def validate_day(habit: Habit, day: date) -> None:
    if day > local_today():
        raise ValueError("Будущие даты недоступны")
    if day < habit_created_date(habit):
        raise ValueError("Дата раньше создания привычки")


def get_completion(session: Session, habit_id: int, day: date) -> Completion | None:
    return session.scalar(
        select(Completion).where(Completion.habit_id == habit_id, Completion.date == day)
    )


def clear_completion(session: Session, habit_id: int, day: date) -> None:
    record = get_completion(session, habit_id, day)
    if record is not None:
        session.delete(record)
        session.commit()


def toggle_binary(session: Session, habit: Habit, day: date) -> Completion | None:
    """Чекбокс: создать/снять done. Возвращает запись или None, если сняли."""
    validate_day(habit, day)
    record = get_completion(session, habit.id, day)
    if record is not None and record.status == "done":
        session.delete(record)
        session.commit()
        return None
    return _upsert(session, habit, day, status="done", value=None)


def set_numeric(session: Session, habit: Habit, day: date, value: float) -> Completion | None:
    """Сохранить числовое значение. 0 — снять отметку."""
    validate_day(habit, day)
    if value is None or value < 0:
        raise ValueError("Значение должно быть неотрицательным")
    if value <= 0:
        clear_completion(session, habit.id, day)
        return None
    target = float(habit.target_value or 0)
    status = "done" if value >= target > 0 else "partial"
    return _upsert(session, habit, day, status=status, value=value)


def skips_used(session: Session, habit: Habit, day: date, exclude_day: date | None = None) -> int:
    start, end = month_bounds(day)
    count = 0
    rows = session.scalars(
        select(Completion).where(
            Completion.habit_id == habit.id,
            Completion.date >= start,
            Completion.date <= end,
            Completion.status == "skipped",
        )
    ).all()
    for row in rows:
        if exclude_day is not None and row.date == exclude_day:
            continue
        count += 1
    return count


def skips_left(session: Session, habit: Habit, day: date) -> int:
    used = skips_used(session, habit, day)
    return max(0, habit.monthly_skip_limit - used)


def can_skip(session: Session, habit: Habit, day: date) -> bool:
    record = get_completion(session, habit.id, day)
    if record is not None and record.status == "skipped":
        return True  # повторное нажатие снимает пропуск
    return skips_left(session, habit, day) > 0


def toggle_skip(session: Session, habit: Habit, day: date) -> tuple[Completion | None, str | None]:
    """Поставить/снять пропуск. Возвращает (запись, ошибка)."""
    validate_day(habit, day)
    record = get_completion(session, habit.id, day)
    if record is not None and record.status == "skipped":
        session.delete(record)
        session.commit()
        return None, None
    used = skips_used(session, habit, day, exclude_day=day)
    if used >= habit.monthly_skip_limit:
        return record, SKIP_LIMIT_MESSAGE
    return _upsert(session, habit, day, status="skipped", value=None), None


def _upsert(
    session: Session, habit: Habit, day: date, *, status: str, value: float | None
) -> Completion:
    record = get_completion(session, habit.id, day)
    if record is None:
        record = Completion(habit_id=habit.id, date=day, status=status, value=value)
        session.add(record)
    else:
        record.status = status
        record.value = None if status == "skipped" else value
    session.commit()
    session.refresh(record)
    return record
