"""Серии выполнения привычек (раздел 9.4)."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from ..models import Habit
from ..utils import plural
from .schedule import (
    habit_created_date,
    load_completions,
    scheduled_dates,
    week_counts,
    week_end,
    week_start,
)


def streak_unit(habit: Habit) -> str:
    """Единица измерения серии: недели для times_per_week, иначе дни."""
    return "weeks" if habit.schedule_type == "times_per_week" else "days"


def streak_label(habit: Habit, value: int) -> str:
    """Человекочитаемая подпись серии, например «12 дней подряд»."""
    n = max(0, int(value))
    if streak_unit(habit) == "weeks":
        return f"{n} {plural(n, 'неделя', 'недели', 'недель')} подряд"
    return f"{n} {plural(n, 'день', 'дня', 'дней')} подряд"


def current_streak(session: Session, habit: Habit, today: date) -> int:
    """Текущая серия выполнения с учётом правил 9.4."""
    return _streaks(session, habit, today)[0]


def previous_streak(session: Session, habit: Habit, today: date) -> int:
    """Длина завершённого участка серии непосредственно перед текущим."""
    return _streaks(session, habit, today)[1]


def best_streak(session: Session, habit: Habit, today: date) -> int:
    """Лучшая серия за всю историю привычки."""
    return _streaks(session, habit, today)[2]


def _streaks(session: Session, habit: Habit, today: date) -> tuple[int, int, int]:
    """Возвращает (current, previous, best) для привычки."""
    if habit.schedule_type == "times_per_week":
        return _week_streaks(session, habit, today)
    return _day_streaks(session, habit, today)


def _day_streaks(session: Session, habit: Habit, today: date) -> tuple[int, int, int]:
    """Серии для daily/weekdays: считаем по запланированным датам."""
    created = habit_created_date(habit)
    if today < created:
        return 0, 0, 0

    days = scheduled_dates(habit, created, today)
    if not days:
        return 0, 0, 0

    cmap = load_completions(session, days[0], days[-1], [habit.id])

    # Статусы по датам в хронологическом порядке.
    statuses: list[str | None] = []
    for day in days:
        record = cmap.get((habit.id, day))
        statuses.append(record.status if record is not None else None)

    # Незавершённая СЕГОДНЯШНЯЯ запланированная дата не обрывает серию
    # (пример 9.4: Пн/Ср/Пт, Пт сегодня не отмечен → 2). Незакрытая дата
    # в прошлом — обычный разрыв: серия начинается заново.
    if statuses and days[-1] == today and statuses[-1] not in ("done", "skipped"):
        statuses = statuses[:-1]

    # Текущая серия: идём назад по статусам, пропуски нейтральны.
    current = 0
    index = len(statuses) - 1
    while index >= 0 and statuses[index] in ("done", "skipped"):
        if statuses[index] == "done":
            current += 1
        index -= 1

    # Предыдущая завершённая серия — участок сразу перед разрывом.
    previous = 0
    if index >= 0:
        index -= 1
        while index >= 0 and statuses[index] in ("done", "skipped"):
            if statuses[index] == "done":
                previous += 1
            index -= 1

    segments = _day_segments(statuses)
    best = max(segments) if segments else 0
    return current, previous, best


def _day_segments(statuses: list[str | None]) -> list[int]:
    """Выделяет последовательные завершённые участки серии.

    done -> +1 к текущему участку.
    skipped -> не рвёт и не увеличивает.
    отсутствие записи/partial/любой иной статус -> разрыв участка.
    Участок попадает в результат только если в нём есть хотя бы один done.
    """
    segments: list[int] = []
    current = 0
    has_done = False

    for status in statuses:
        if status == "done":
            current += 1
            has_done = True
        elif status == "skipped":
            # Нейтральный день: серия не рвётся и не растёт.
            continue
        else:
            # Пропуск выполнения (нет записи, partial и т.п.) — разрыв.
            if has_done:
                segments.append(current)
            current = 0
            has_done = False

    if has_done:
        segments.append(current)
    return segments


def _week_streaks(session: Session, habit: Habit, today: date) -> tuple[int, int, int]:
    """Серии для times_per_week: считаем по календарным неделям (Пн-Вс)."""
    created = habit_created_date(habit)
    if today < created:
        return 0, 0, 0

    target = habit.times_per_week or 0
    if target <= 0:
        return 0, 0, 0

    first = week_start(created)
    last = week_start(today)
    if last < first:
        return 0, 0, 0

    # Загружаем отметки за весь охватываемый диапазон недель.
    cmap = load_completions(session, first, week_end(last), [habit.id])

    weeks: list[date] = []
    cursor = first
    while cursor <= last:
        weeks.append(cursor)
        cursor += timedelta(days=7)

    # Определяем успешность недель.
    successes: list[bool] = []
    for ws in weeks:
        done, skipped = week_counts(habit, ws + timedelta(days=6), cmap)
        successes.append((done + skipped) >= target)

    # Незакрытая текущая неделя не рвёт серию: начинаем с предыдущей.
    if weeks and weeks[-1] == last and not successes[-1]:
        successes = successes[:-1]

    segments = _bool_segments(successes)
    current = segments[-1] if segments else 0
    previous = segments[-2] if len(segments) >= 2 else 0
    best = max(segments) if segments else 0
    return current, previous, best


def _bool_segments(flags: list[bool]) -> list[int]:
    """Разбивает список успехов по неделям на последовательные участки."""
    segments: list[int] = []
    current = 0
    for ok in flags:
        if ok:
            current += 1
        else:
            if current > 0:
                segments.append(current)
            current = 0
    if current > 0:
        segments.append(current)
    return segments
