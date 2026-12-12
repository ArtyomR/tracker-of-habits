"""Статистика и агрегаты для экранов трекера (разделы 9.5-9.8)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import floor
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import local_now
from ..models import Completion, Habit
from ..utils import plural
from . import completions as completion_service
from . import dates as date_labels
from .schedule import (
    active_habits,
    habit_created_date,
    habits_for_day,
    load_completions,
    scheduled_dates,
    week_end,
    week_start,
)
from .streaks import best_streak, current_streak, previous_streak, streak_label, streak_unit


@dataclass
class PeriodStat:
    """Агрегат выполнения привычки за период."""

    days: int
    done: int
    expected: int
    skipped: int
    percent: int | None


# ---------------------------------------------------------------------------
# Базовые агрегаты
# ---------------------------------------------------------------------------


def _percent(done: int, expected: int, skipped: int) -> int | None:
    """Процент выполнения по формуле 9.5."""
    denom = expected - skipped
    if denom <= 0:
        return None
    value = round(100 * done / denom)
    return max(0, min(100, value))


def _expected_for_period(habit: Habit, start: date, end: date) -> int:
    """Ожидаемое количество выполнений за период [start, end]."""
    if end < start:
        return 0
    if habit.schedule_type == "times_per_week":
        days = (end - start).days + 1
        n = habit.times_per_week or 0
        return round(n * days / 7)
    # daily / weekdays — считаем запланированные даты не раньше создания.
    return len(scheduled_dates(habit, start, end))


def _count_done_skipped(
    session: Session, habit: Habit, start: date, end: date
) -> tuple[int, int]:
    """Возвращает (done, skipped) по отметкам привычки в диапазоне."""
    rows = session.scalars(
        select(Completion).where(
            Completion.habit_id == habit.id,
            Completion.date >= start,
            Completion.date <= end,
        )
    ).all()
    done = sum(1 for r in rows if r.status == "done")
    skipped = sum(1 for r in rows if r.status == "skipped")
    return done, skipped


def period_stat(session: Session, habit: Habit, today: date, days: int) -> PeriodStat:
    """Статистика привычки за период из `days` дней, заканчивающийся today."""
    days = max(1, int(days))
    start = today - timedelta(days=days - 1)
    expected = _expected_for_period(habit, start, today)
    done, skipped = _count_done_skipped(session, habit, start, today)
    return PeriodStat(
        days=days,
        done=done,
        expected=expected,
        skipped=skipped,
        percent=_percent(done, expected, skipped),
    )


def day_progress(session: Session, day: date) -> tuple[int, int]:
    """(выполнено, запланировано) для дня через schedule.habits_for_day."""
    habits = habits_for_day(session, day)
    if not habits:
        return 0, 0
    cmap = load_completions(session, day, day, [h.id for h in habits])
    done = sum(
        1
        for h in habits
        if (rec := cmap.get((h.id, day))) is not None and rec.status == "done"
    )
    return done, len(habits)


# ---------------------------------------------------------------------------
# «Лучше, чем вчера» (9.6)
# ---------------------------------------------------------------------------


def _fmt_habits_count(n: int) -> str:
    return f"{n} {plural(n, 'привычка', 'привычки', 'привычек')}"


def _fmt_habits_genitive(n: int) -> str:
    # «из 5 привычек» / «из 1 привычки» / «из 2 привычек»
    return f"{n} {plural(n, 'привычки', 'привычек', 'привычек')}"


def better_than_yesterday(
    session: Session, today: date, now: datetime | None = None
) -> list[dict]:
    """1-2 строки мотивации для экрана «Сегодня» (раздел 9.6)."""
    now = now or local_now()
    yesterday = today - timedelta(days=1)

    done_today, expected_today = day_progress(session, today)
    done_yesterday, expected_yesterday = day_progress(session, yesterday)

    lines: list[dict[str, str]] = []

    # Слот A — статус дня.
    slot_a: dict[str, str] | None = None
    if expected_today > 0 and done_today == expected_today:
        slot_a = {
            "kind": "success",
            "text": "Все привычки на сегодня выполнены. Отличный день!",
        }
    elif now.hour >= 20 and done_today < expected_today:
        # Есть невыполненные (в том числе когда ничего не сделано).
        slot_a = {
            "kind": "fire",
            "text": "Ты пропустил сегодня — аяяй, завтра не пропускаем.",
        }
    elif done_today < done_yesterday:
        slot_a = {
            "kind": "warning",
            "text": (
                f"Вчера вы сделали {done_yesterday} из {_fmt_habits_genitive(expected_yesterday)}. "
                f"Сегодня {done_today} из {_fmt_habits_genitive(expected_today)} — подтянитесь!"
            ),
        }
    elif done_today > done_yesterday:
        slot_a = {
            "kind": "success",
            "text": (
                f"Отлично: сегодня {done_today} из {_fmt_habits_genitive(expected_today)} — больше, "
                f"чем вчера ({done_yesterday} из {_fmt_habits_genitive(expected_yesterday)})."
            ),
        }
    else:
        slot_a = {
            "kind": "info",
            "text": (
                f"Пока идёте ровно, как вчера: {done_today} из {_fmt_habits_genitive(expected_today)}. "
                "Есть куда прибавить."
            ),
        }

    lines.append(slot_a)

    # Слот B — серия.
    slot_b = _streak_slot(session, today)
    if slot_b is not None:
        lines.append(slot_b)

    return lines[:2]


def _streak_slot(session: Session, today: date) -> dict[str, str] | None:
    """Вторая строка блока «Лучше, чем вчера»: про серию."""
    habits = active_habits(session)
    best_candidate: tuple[int, int, int, Habit] | None = None  # (current, best, prev, habit)
    for habit in habits:
        cur = current_streak(session, habit, today)
        if cur <= 0:
            continue
        prev = previous_streak(session, habit, today)
        bst = best_streak(session, habit, today)
        # Выбираем привычку с максимальной текущей серией.
        key = (cur, bst)
        if best_candidate is None or key > (best_candidate[0], best_candidate[1]):
            best_candidate = (cur, bst, prev, habit)

    if best_candidate is None:
        return None

    cur, bst, prev, habit = best_candidate
    unit = streak_unit(habit)

    if cur > prev and prev > 0:
        delta = cur - prev
        if unit == "weeks":
            text = (
                f"Вы держитесь уже на {delta} {plural(delta, 'неделю', 'недели', 'недель')} дольше, "
                "чем в прошлый раз."
            )
        else:
            text = (
                f"Вы держитесь уже на {delta} {plural(delta, 'день', 'дня', 'дней')} дольше, "
                "чем в прошлый раз."
            )
        return {"kind": "success", "text": text}

    if cur == bst and cur >= 3:
        if unit == "weeks":
            text = f"Это ваша лучшая серия: {cur} {plural(cur, 'неделя', 'недели', 'недель')} подряд!"
        else:
            text = f"Это ваша лучшая серия: {cur} {plural(cur, 'день', 'дня', 'дней')} подряд!"
        return {"kind": "success", "text": text}

    return None

# ---------------------------------------------------------------------------
# «Статистика и ваша польза» (9.7)
# ---------------------------------------------------------------------------

# Нормализация единиц: ключ -> каноническая группа
_UNIT_ALIASES = {
    "pages": "pages",
    "page": "pages",
    "страниц": "pages",
    "страницы": "pages",
    "страница": "pages",
    "стр": "pages",
    "glasses": "glasses",
    "glass": "glasses",
    "стаканов": "glasses",
    "стакана": "glasses",
    "стакан": "glasses",
    "minutes": "minutes",
    "minute": "minutes",
    "минут": "minutes",
    "минуты": "minutes",
    "минута": "minutes",
    "мин": "minutes",
    "km": "km",
    "км": "km",
    "километров": "km",
    "километра": "km",
    "километр": "km",
    "hours": "hours",
    "hour": "hours",
    "часов": "hours",
    "часа": "hours",
    "час": "hours",
    "ч": "hours",
}

_GROUP_META = {
    "pages": {"icon": "📚", "key": "pages"},
    "glasses": {"icon": "💧", "key": "glasses"},
    "minutes": {"icon": "⏱️", "key": "minutes"},
    "km": {"icon": "🏃", "key": "km"},
    "hours": {"icon": "🕒", "key": "hours"},
}


def _normalize_unit(unit: str | None) -> str | None:
    """Нормализует единицу измерения к канонической группе."""
    if not unit:
        return None
    raw = unit.strip().lower()
    if not raw:
        return None
    if raw in _UNIT_ALIASES:
        return _UNIT_ALIASES[raw]
    for alias, group in _UNIT_ALIASES.items():
        if raw.startswith(alias):
            return group
    return None


def _format_value(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.1f}".replace(".", ",")


def _hours_word(value: float) -> str:
    """Слово «час» для целого или дробного количества часов."""
    if abs(value - round(value)) < 1e-9:
        return plural(int(round(value)), "час", "часа", "часов")
    # Дробное количество в русском требует родительного падежа единственного числа.
    return "часа"


def _useful_text(group: str, total: float, days: int) -> str:
    days = max(1, days)
    if group == "pages":
        books = floor(total / 160)
        pages_word = plural(int(round(total)), "страница", "страницы", "страниц")
        base = f"За месяц вы прочитали {_format_value(total)} {pages_word}."
        if books >= 1:
            base += f" Это примерно {books} {plural(books, 'книга', 'книги', 'книг')}!"
        return base
    if group == "glasses":
        liters = total * 0.25
        norm = 2 * days
        glasses_word = plural(int(round(total)), "стакан", "стакана", "стаканов")
        base = f"Вы выпили {_format_value(total)} {glasses_word} — это {_format_value(liters)} л"
        if liters > norm + 1e-9:
            base += f", на {_format_value(liters - norm)} л больше нормы."
        elif liters < norm - 1e-9:
            base += f", до нормы осталось {_format_value(norm - liters)} л."
        else:
            base += ", ровно норма 2 л в день."
        return base
    if group == "minutes":
        hours = total / 60
        minutes_word = plural(int(round(total)), "минута", "минуты", "минут")
        if hours >= 1:
            whole_hours = floor(hours)
            hours_word = plural(whole_hours, "час", "часа", "часов")
            return (
                f"Вы сэкономили {_format_value(total)} {minutes_word} — это "
                f"{whole_hours} {hours_word} свободного времени."
            )
        return f"Вы сэкономили {_format_value(total)} {minutes_word} — это меньше часа свободного времени."
    if group == "km":
        km_word = plural(int(round(total)), "километр", "километра", "километров")
        return f"Вы прошли {_format_value(total)} {km_word} за месяц."
    if group == "hours":
        avg = total / days
        return f"В среднем {_format_value(avg)} {_hours_word(avg)} в день — хороший результат."
    return f"{_format_value(total)} за месяц."


def useful_cards(session: Session, today: date) -> list[dict]:
    """Карточки пользы за текущий месяц (раздел 9.7)."""
    month_start = today.replace(day=1)
    days_in_period = today.day

    rows = session.scalars(
        select(Completion).where(Completion.date >= month_start, Completion.date <= today)
    ).all()
    if not rows:
        return []

    habit_ids = {r.habit_id for r in rows}
    habits = {
        h.id: h
        for h in session.scalars(select(Habit).where(Habit.id.in_(habit_ids))).all()
    }

    totals: dict[str, float] = {}
    total_marks = 0

    for row in rows:
        habit = habits.get(row.habit_id)
        if habit is None or habit.is_archived:
            continue
        if row.status == "done":
            total_marks += 1
        elif row.status == "partial":
            pass
        else:
            continue

        if habit.goal_type == "numeric":
            if row.value is None:
                continue
            group = _normalize_unit(habit.unit)
            if group is None:
                continue
            totals[group] = totals.get(group, 0.0) + float(row.value)
        # binary done учитывается только в total_marks

    cards: list[dict] = []
    month_name = date_labels.MONTHS_NOMINATIVE[today.month - 1].lower()
    caption = f"За {month_name}"

    for group in ["pages", "glasses", "minutes", "km", "hours"]:
        total = totals.get(group)
        if total is None or total <= 0:
            continue
        meta = _GROUP_META[group]
        cards.append(
            {
                "key": meta["key"],
                "icon": meta["icon"],
                "value": _format_value(total),
                "text": _useful_text(group, total, days_in_period),
                "caption": caption,
            }
        )
        if len(cards) >= 3:
            break

    if cards:
        return cards[:3]

    if total_marks > 0:
        return [
            {
                "key": "total",
                "icon": "✅",
                "value": str(total_marks),
                "text": f"{total_marks} {plural(total_marks, 'отметка', 'отметки', 'отметок')} за месяц",
                "caption": caption,
            }
        ]

    return []


# ---------------------------------------------------------------------------
# Календарь (9.8)
# ---------------------------------------------------------------------------


def _month_grid(year: int, month: int) -> list[list[date]]:
    """Сетка календаря Пн-Вс, включает дни соседних месяцев."""
    first = date(year, month, 1)
    # Понедельник на или перед первым днём месяца.
    start = first - timedelta(days=first.weekday())
    # Последний день месяца.
    if month == 12:
        last = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    end = last + timedelta(days=(6 - last.weekday()))

    weeks: list[list[date]] = []
    cursor = start
    while cursor <= end:
        week = [cursor + timedelta(days=i) for i in range(7)]
        weeks.append(week)
        cursor += timedelta(days=7)
    return weeks


def _day_ratio(done: int, expected: int, skipped: int) -> float | None:
    denom = expected - skipped
    if denom <= 0:
        return None
    return done / denom


def _ratio_level(ratio: float | None, done: int, expected: int, skipped: int) -> int:
    """Уровень заливки 0..4 по правилам 9.8."""
    denom = expected - skipped
    if denom <= 0 or ratio is None:
        return 0
    if done <= 0:
        return 0
    pct = ratio * 100
    if pct >= 100:
        return 4
    if pct >= 67:
        return 3
    if pct >= 34:
        return 2
    if pct >= 1:
        return 1
    return 0


def _month_prev_next(year: int, month: int) -> tuple[dict, dict]:
    prev_month = month - 1
    prev_year = year
    if prev_month < 1:
        prev_month = 12
        prev_year -= 1
    next_month = month + 1
    next_year = year
    if next_month > 12:
        next_month = 1
        next_year += 1
    return {"year": prev_year, "month": prev_month}, {"year": next_year, "month": next_month}


def calendar_month(session: Session, today: date, year: int, month: int) -> dict:
    """Данные календаря за месяц (раздел 9.8)."""
    weeks_grid = _month_grid(year, month)
    all_days = [d for week in weeks_grid for d in week]
    if not all_days:
        all_days = []

    habits = session.scalars(select(Habit).order_by(Habit.created_at.desc(), Habit.name)).all()
    # Для календаря учитываем привычки (включая архивные) по их истории.
    # Видимость: привычка существовала на дату и (не архивна или архивна — но история остаётся).
    # По спеке "архив исключается" из некоторых мест, но календарь показывает историю.
    # Уточнение из спеки 9.8: "считаем expected..." обычно по активным/существовавшим.
    # Будем учитывать все привычки, которые были созданы к дате; архивные тоже имеют историю,
    # но на сегодня они не показываются в "Сегодня" — для календаря разумно учитывать неархивные
    # и архивные? Спека 14.1 говорит "архив исключается" (из streak/stats где указано).
    # Для календаря безопаснее учитывать неархивные + архивные до/после? Но проще: все привычки,
    # созданные на дату. При этом day_details использует habits_for_day (только неархивные).
    # Чтобы календарь был консистентен с day_details, для expected используем неархивные.
    active = [h for h in habits if not h.is_archived]

    # Предзагрузка отметок за весь видимый диапазон.
    if all_days:
        cmap = load_completions(session, all_days[0], all_days[-1], [h.id for h in active])
    else:
        cmap = {}

    def is_visible_on(habit: Habit, day: date) -> bool:
        """Видима ли привычка в календаре на эту дату."""
        if habit.is_archived:
            return False
        if day < habit_created_date(habit):
            return False
        if habit.schedule_type == "weekdays":
            return day.isoweekday() in habit.weekdays_list
        if habit.schedule_type == "times_per_week":
            # Привычка видима, пока неделя не закрыта на этот день.
            done_u = skip_u = 0
            cursor = max(week_start(day), habit_created_date(habit))
            while cursor <= min(week_end(day), day):
                rec = cmap.get((habit.id, cursor))
                if rec is not None:
                    if rec.status == "done":
                        done_u += 1
                    elif rec.status == "skipped":
                        skip_u += 1
                cursor += timedelta(days=1)
            return (done_u + skip_u) < (habit.times_per_week or 0)
        return True

    def expected_for_day(day: date) -> int:
        if day > today:
            return 0
        expected = 0
        for habit in active:
            if day < habit_created_date(habit):
                continue
            if habit.schedule_type == "daily":
                expected += 1
            elif habit.schedule_type == "weekdays":
                if day.isoweekday() in habit.weekdays_list:
                    expected += 1
            elif habit.schedule_type == "times_per_week":
                # Для weekly в календаре считаем как "запланировано на день",
                # если привычка видима в этот день (незакрытая неделя).
                if is_visible_on(habit, day):
                    expected += 1
        return expected

    def done_for_day(day: date) -> tuple[int, int, bool]:
        done = 0
        skipped = 0
        has_skip = False
        for habit in active:
            rec = cmap.get((habit.id, day))
            if rec is None:
                continue
            if rec.status == "done":
                # Считаем done, если привычка была актуальна в этот день.
                if day >= habit_created_date(habit):
                    # Для weekly done засчитывается даже если день не "видим" по расписанию?
                    # Отметка есть — считаем.
                    if habit.schedule_type == "weekdays":
                        if day.isoweekday() in habit.weekdays_list:
                            done += 1
                    else:
                        # daily или times_per_week: любой день после создания
                        done += 1
            elif rec.status == "skipped":
                if day >= habit_created_date(habit):
                    if habit.schedule_type == "weekdays":
                        if day.isoweekday() in habit.weekdays_list:
                            skipped += 1
                            has_skip = True
                    else:
                        skipped += 1
                        has_skip = True
        return done, skipped, has_skip

    flat: list[dict] = []
    weeks_out: list[list[dict]] = []
    summary_done = summary_expected = summary_skipped = 0
    has_any_mark = False

    for week in weeks_grid:
        week_cells: list[dict] = []
        for day in week:
            in_month = day.month == month and day.year == year
            is_future = day > today
            exp = expected_for_day(day)
            done, skipped, has_skip = done_for_day(day)
            if done > 0 or skipped > 0:
                if in_month:
                    has_any_mark = True
            ratio = _day_ratio(done, exp, skipped)
            level = _ratio_level(ratio, done, exp, skipped)
            cell = {
                "date": day,
                "day": day.day,
                "in_month": in_month,
                "is_today": day == today,
                "is_future": is_future,
                "done": done,
                "expected": exp,
                "skipped": skipped,
                "ratio": ratio,
                "level": level,
                "has_skip": has_skip,
            }
            week_cells.append(cell)
            flat.append(cell)
            if in_month and not is_future:
                summary_done += done
                summary_expected += exp
                summary_skipped += skipped
        weeks_out.append(week_cells)

    prev, nxt = _month_prev_next(year, month)
    return {
        "year": year,
        "month": month,
        "label": f"{date_labels.MONTHS_NOMINATIVE[month - 1]} {year}",
        "weeks": weeks_out,
        "days": flat,
        "summary": {
            "done": summary_done,
            "expected": summary_expected,
            "skipped": summary_skipped,
            "percent": _percent(summary_done, summary_expected, summary_skipped),
        },
        "prev": prev,
        "next": nxt,
        "empty": not has_any_mark,
    }


# ---------------------------------------------------------------------------
# Детали дня (9.8 / экран календаря)
# ---------------------------------------------------------------------------


def day_details(session: Session, day: date) -> dict:
    """Детали выбранного дня для календаря/экрана дня."""
    habits = habits_for_day(session, day)
    cmap = load_completions(session, day, day, [h.id for h in habits]) if habits else {}

    items: list[dict[str, Any]] = []
    done_count = 0
    skipped_count = 0

    for habit in habits:
        completion = cmap.get((habit.id, day))
        status = completion.status if completion else None
        is_done = status == "done"
        is_partial = status == "partial"
        is_skipped = status == "skipped"
        if is_done:
            done_count += 1
        if is_skipped:
            skipped_count += 1

        items.append(
            {
                "habit": habit,
                "completion": completion,
                "status": status,
                "done": is_done,
                "partial": is_partial,
                "skipped": is_skipped,
                "value": completion.value if completion else None,
                "target": habit.target_value,
                "skips_left": completion_service.skips_left(session, habit, day),
                "can_skip": completion_service.can_skip(session, habit, day),
            }
        )

    expected = len(habits)
    return {
        "date": day,
        "habits": items,
        "done": done_count,
        "expected": expected,
        "percent": _percent(done_count, expected, skipped_count),
        "skipped": skipped_count,
        "is_future": day > local_now().date(),
    }


# ---------------------------------------------------------------------------
# Статистика привычки (9.8)
# ---------------------------------------------------------------------------


def _week_periods(start: date, end: date) -> list[tuple[date, date]]:
    """Список недель (Пн-Вс), пересекающих период [start, end]."""
    if end < start:
        return []
    periods: list[tuple[date, date]] = []
    cursor = week_start(start)
    last = week_start(end)
    while cursor <= last:
        ws = cursor
        we = cursor + timedelta(days=6)
        periods.append((max(ws, start), min(we, end)))
        cursor += timedelta(days=7)
    return periods


def habit_stats(session: Session, habit: Habit, today: date, days: int = 7) -> dict:
    """Статистика конкретной привычки за период (раздел 9.8)."""
    days = max(1, int(days))
    start = today - timedelta(days=days - 1)
    period = period_stat(session, habit, today, days)

    # Дни периода.
    day_rows: list[dict[str, Any]] = []
    cmap = load_completions(session, start, today, [habit.id])
    cursor = start
    while cursor <= today:
        rec = cmap.get((habit.id, cursor))
        if rec is None:
            status = "miss"
        else:
            status = rec.status  # done/partial/skipped
        day_rows.append(
            {
                "date": cursor,
                "status": status,
                "value": rec.value if rec else None,
                "target": habit.target_value,
            }
        )
        cursor += timedelta(days=1)

    # Недельные строки.
    week_rows: list[dict[str, Any]] = []
    for ws, we in _week_periods(start, today):
        expected = _expected_for_period(habit, ws, we)
        done, skipped = _count_done_skipped(session, habit, ws, we)
        week_rows.append(
            {
                "label": date_labels.week_range_label(ws, we),
                "done": done,
                "expected": expected,
                "percent": _percent(done, expected, skipped),
            }
        )

    # Пропуски за текущий месяц (относительно today).
    used_skips = completion_service.skips_used(session, habit, today)

    has_any = session.scalar(
        select(Completion.id).where(
            Completion.habit_id == habit.id,
            Completion.date >= start,
            Completion.date <= today,
            Completion.status.in_(["done", "partial", "skipped"]),
        )
    )

    return {
        "period": period,
        "current": current_streak(session, habit, today),
        "best": best_streak(session, habit, today),
        "unit": streak_unit(habit),
        "days": day_rows,
        "weeks": week_rows,
        "skips_used": used_skips,
        "skips_limit": habit.monthly_skip_limit,
        "empty": has_any is None,
    }


# ---------------------------------------------------------------------------
# Общая статистика (9.8)
# ---------------------------------------------------------------------------


def _habit_history_bounds(habit: Habit, today: date) -> tuple[date, date] | None:
    start = habit_created_date(habit)
    end = today
    if habit.is_archived and habit.archived_at is not None:
        end = min(end, habit.archived_at.date())
    if end < start:
        return None
    return start, end


def _count_for_habit_all_time(session: Session, habit: Habit, today: date) -> tuple[int, int, int]:
    """(done, expected, skipped) за всё время привычки (до архивации включительно)."""
    bounds = _habit_history_bounds(habit, today)
    if bounds is None:
        return 0, 0, 0
    start, end = bounds
    if habit.schedule_type == "times_per_week":
        # Ожидаемое по всем неделям, которые пересекают период.
        # Считаем по формуле round(N*days/7) для фактического диапазона.
        expected = _expected_for_period(habit, start, end)
    else:
        expected = len(scheduled_dates(habit, start, end))
    rows = session.scalars(
        select(Completion).where(
            Completion.habit_id == habit.id,
            Completion.date >= start,
            Completion.date <= end,
        )
    ).all()
    done = sum(1 for r in rows if r.status == "done")
    skipped = sum(1 for r in rows if r.status == "skipped")
    return done, expected, skipped


def overall_stats(session: Session, today: date) -> dict:
    """Общая статистика по всем привычкам (раздел 9.8)."""
    habits = session.scalars(select(Habit).order_by(Habit.created_at.desc(), Habit.name)).all()
    active = [h for h in habits if not h.is_archived]

    # Все отметки done (для агрегатов).
    done_rows = session.scalars(
        select(Completion).where(Completion.status == "done")
    ).all()
    total_done = len(done_rows)

    # Активные дни (хотя бы 1 done).
    active_days = len({r.date for r in done_rows})

    # Общий процент: по всем привычкам включая архивные до архивации.
    total_expected = 0
    total_skipped = 0
    total_done_for_percent = 0
    for habit in habits:
        d, e, s = _count_for_habit_all_time(session, habit, today)
        total_done_for_percent += d
        total_expected += e
        total_skipped += s
    percent = _percent(total_done_for_percent, total_expected, total_skipped)

    # Самая длинная серия среди всех привычек.
    longest = 0
    for habit in habits:
        longest = max(longest, best_streak(session, habit, today))

    # Топ-3 активных по проценту за 30 дней, минимум 7 дней истории.
    top_candidates: list[dict[str, Any]] = []
    for habit in active:
        created = habit_created_date(habit)
        history_days = (today - created).days + 1
        if history_days < 7:
            continue
        ps = period_stat(session, habit, today, 30)
        if ps.percent is None:
            # Нет данных для процента — пропускаем.
            continue
        cur = current_streak(session, habit, today)
        top_candidates.append(
            {"habit": habit, "percent": ps.percent, "streak": cur, "_current": cur}
        )
    top_candidates.sort(key=lambda x: (-x["percent"], -x["_current"], x["habit"].name.lower()))
    top_habits = [
        {"habit": x["habit"], "percent": x["percent"], "streak": x["streak"]}
        for x in top_candidates[:3]
    ]

    # Лучший день.
    best_day: dict[str, Any] | None = None
    if done_rows:
        by_day: dict[date, int] = {}
        for r in done_rows:
            by_day[r.date] = by_day.get(r.date, 0) + 1
        # максимум done; при равенстве — более поздняя
        best_date = max(by_day.keys(), key=lambda d: (by_day[d], d))
        best_day = {"date": best_date, "count": by_day[best_date]}

    # Лучшая неделя (ISO).
    best_week: dict[str, Any] | None = None
    if done_rows:
        by_week: dict[date, int] = {}
        for r in done_rows:
            ws = week_start(r.date)
            by_week[ws] = by_week.get(ws, 0) + 1
        best_ws = max(by_week.keys(), key=lambda d: (by_week[d], d))
        best_week = {
            "start": best_ws,
            "end": week_end(best_ws),
            "count": by_week[best_ws],
        }

    # Лучший месяц.
    best_month: dict[str, Any] | None = None
    if done_rows:
        by_month: dict[tuple[int, int], int] = {}
        for r in done_rows:
            key = (r.date.year, r.date.month)
            by_month[key] = by_month.get(key, 0) + 1
        best_m = max(by_month.keys(), key=lambda k: (by_month[k], k))
        best_month = {"year": best_m[0], "month": best_m[1], "count": by_month[best_m]}

    # Активность 12 недель.
    activity_12w: list[dict[str, Any]] = []
    current_week_start = week_start(today)
    first_week = current_week_start - timedelta(days=7 * 11)
    week_counts_map: dict[date, int] = {}
    for r in done_rows:
        ws = week_start(r.date)
        if first_week <= ws <= current_week_start:
            week_counts_map[ws] = week_counts_map.get(ws, 0) + 1
    for i in range(12):
        ws = first_week + timedelta(days=7 * i)
        activity_12w.append({"week_start": ws, "count": week_counts_map.get(ws, 0)})

    # Распределение по дням недели (Пн..Вс).
    weekday_dist = [0, 0, 0, 0, 0, 0, 0]
    for r in done_rows:
        weekday_dist[r.date.weekday()] += 1

    # Пончик по категориям (done за 30 дней).
    cutoff_30 = today - timedelta(days=29)
    recent_done = [r for r in done_rows if cutoff_30 <= r.date <= today]
    cat_counts: dict[str, dict[str, Any]] = {}
    # Нужны категории привычек.
    habit_map = {h.id: h for h in habits}
    # preload categories
    cat_ids = {h.category_id for h in habits if h.category_id is not None}
    categories = {}
    if cat_ids:
        from ..models import Category
        categories = {
            c.id: c
            for c in session.scalars(select(Category).where(Category.id.in_(cat_ids))).all()
        }
    for r in recent_done:
        habit = habit_map.get(r.habit_id)
        if habit is None or habit.category_id is None:
            name = "Без категории"
            color = "#9CA3AF"
            key = "__none__"
        else:
            cat = categories.get(habit.category_id)
            if cat is None:
                name = "Без категории"
                color = "#9CA3AF"
                key = "__none__"
            else:
                name = cat.name
                color = cat.color
                key = str(cat.id)
        if key not in cat_counts:
            cat_counts[key] = {"name": name, "color": color, "count": 0}
        cat_counts[key]["count"] += 1
    category_donut = sorted(cat_counts.values(), key=lambda x: (-x["count"], x["name"]))

    # Тепловая карта 90 дней.
    heatmap_90: list[dict[str, Any]] = []
    start_90 = today - timedelta(days=89)
    heat_counts: dict[date, int] = {}
    for r in done_rows:
        if start_90 <= r.date <= today:
            heat_counts[r.date] = heat_counts.get(r.date, 0) + 1
    for i in range(90):
        d = start_90 + timedelta(days=i)
        heatmap_90.append({"date": d, "count": heat_counts.get(d, 0)})

    return {
        "total_done": total_done,
        "active_habits": len(active),
        "active_days": active_days,
        "percent": percent,
        "longest_streak": longest,
        "top_habits": top_habits,
        "best_day": best_day,
        "best_week": best_week,
        "best_month": best_month,
        "activity_12w": activity_12w,
        "weekday_dist": weekday_dist,
        "category_donut": category_donut,
        "heatmap_90": heatmap_90,
        "empty": total_done == 0,
    }
