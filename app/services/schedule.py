"""Расписания привычек: «запланирована ли привычка на дату» (раздел 9.1)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Completion, Habit

CompletionMap = dict[tuple[int, date], Completion]


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def week_end(day: date) -> date:
    return week_start(day) + timedelta(days=6)


def parse_weekdays(raw: str | None) -> list[int]:
    if not raw:
        return []
    result: set[int] = set()
    for chunk in str(raw).split(","):
        chunk = chunk.strip()
        if chunk.isdigit() and 1 <= int(chunk) <= 7:
            result.add(int(chunk))
    return sorted(result)


def weekdays_to_str(days: list[int] | tuple[int, ...] | set[int]) -> str:
    return ",".join(str(d) for d in sorted({int(d) for d in days if 1 <= int(d) <= 7}))


def habit_created_date(habit: Habit) -> date:
    return habit.created_at.date()


def is_scheduled_day(habit: Habit, day: date) -> bool:
    """Запланирована ли привычка на календарный день (без учёта недельной цели)."""
    if day < habit_created_date(habit):
        return False
    if habit.schedule_type == "weekdays":
        return day.isoweekday() in habit.weekdays_list
    # daily и times_per_week: отметка возможна в любой день
    return True


def scheduled_dates(habit: Habit, start: date, end: date) -> list[date]:
    if end < start:
        return []
    start = max(start, habit_created_date(habit))
    result: list[date] = []
    cursor = start
    while cursor <= end:
        if is_scheduled_day(habit, cursor):
            result.append(cursor)
        cursor += timedelta(days=1)
    return result


def load_completions(
    session: Session,
    start: date,
    end: date,
    habit_ids: list[int] | None = None,
) -> CompletionMap:
    stmt = select(Completion).where(Completion.date >= start, Completion.date <= end)
    if habit_ids is not None:
        if not habit_ids:
            return {}
        stmt = stmt.where(Completion.habit_id.in_(habit_ids))
    items = session.scalars(stmt).all()
    return {(c.habit_id, c.date): c for c in items}


def week_counts(
    habit: Habit, day: date, cmap: CompletionMap, up_to: date | None = None
) -> tuple[int, int]:
    """(done, skipped) за неделю Пн–Вс, опционально только по `up_to` включительно."""
    start = week_start(day)
    end = week_end(day)
    if up_to is not None:
        end = min(end, up_to)
    done = skipped = 0
    cursor = max(start, habit_created_date(habit))
    while cursor <= end:
        record = cmap.get((habit.id, cursor))
        if record is not None:
            if record.status == "done":
                done += 1
            elif record.status == "skipped":
                skipped += 1
        cursor += timedelta(days=1)
    return done, skipped


def week_is_closed(
    habit: Habit, day: date, cmap: CompletionMap, up_to: date | None = None
) -> bool:
    if habit.schedule_type != "times_per_week":
        return False
    done, skipped = week_counts(habit, day, cmap, up_to=up_to)
    return done + skipped >= (habit.times_per_week or 0)


def habit_visible_on(habit: Habit, day: date, cmap: CompletionMap) -> bool:
    if habit.is_archived:
        return False
    if not is_scheduled_day(habit, day):
        return False
    if habit.schedule_type == "times_per_week" and week_is_closed(habit, day, cmap, up_to=day):
        return False
    return True


def habits_for_day(session: Session, day: date) -> list[Habit]:
    """Неархивные привычки, которые показываются на выбранную дату."""
    habits = session.scalars(
        select(Habit).where(Habit.is_archived.is_(False)).order_by(Habit.created_at.desc(), Habit.name)
    ).all()
    candidates = [h for h in habits if habit_created_date(h) <= day]
    if not candidates:
        return []
    cmap = load_completions(session, week_start(day), day, [h.id for h in candidates])
    visible = [h for h in candidates if habit_visible_on(h, day, cmap)]
    return visible


def active_habits(session: Session) -> list[Habit]:
    return list(
        session.scalars(
            select(Habit).where(Habit.is_archived.is_(False)).order_by(Habit.created_at.desc(), Habit.name)
        ).all()
    )


def week_progress(
    habit: Habit, day: date, cmap: CompletionMap, until: date | None = None
) -> tuple[int, int]:
    """(сделано, цель) на неделе: для daily/weekdays — дни, для times_per_week — N."""
    until = until or day
    start = week_start(day)
    end = min(week_end(day), until)
    if habit.schedule_type == "times_per_week":
        done, _ = week_counts(habit, day, cmap, up_to=end)
        return done, habit.times_per_week or 0
    total = len([d for d in scheduled_dates(habit, start, end) if d <= end])
    done = 0
    for d in scheduled_dates(habit, start, end):
        record = cmap.get((habit.id, d))
        if record is not None and record.status == "done":
            done += 1
    return done, total


def created_before(habit: Habit, moment: datetime) -> bool:
    return habit.created_at <= moment


def end_of_day(day: date) -> datetime:
    return datetime.combine(day, time.max)
