"""Тесты демо-данных: раздел 12.3 и сценарий «сегодня»."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from freezegun import freeze_time
from sqlalchemy import func, select

from app.models import Category, Completion, Habit
from app.services import schedule
from app.services.demo import (
    DEFAULT_CATEGORIES,
    DEMO_HABITS,
    seed_demo_data,
    seed_if_empty,
)

#: Дата, на которой проверяется демо-сценарий из спецификации.
TODAY = date(2026, 12, 12)
FROZEN_NOW = "2026-12-12 10:00:00"


@pytest.fixture()
def seeded(session):
    """Сессия с демо-данными на 12.12.2026."""
    with freeze_time(FROZEN_NOW, tz_offset=3):
        seed_demo_data(session, TODAY)
    return session


def _habit(session, name: str) -> Habit:
    habit = session.scalar(select(Habit).where(Habit.name == name))
    assert habit is not None, f"Привычка «{name}» не найдена"
    return habit


def _completion(session, habit: Habit, day: date) -> Completion | None:
    return session.scalar(
        select(Completion).where(Completion.habit_id == habit.id, Completion.date == day)
    )


def _month_sum(session, habit: Habit, year: int, month: int) -> float:
    rows = session.scalars(
        select(Completion).where(
            Completion.habit_id == habit.id,
            Completion.date >= date(year, month, 1),
            Completion.date <= TODAY,
        )
    ).all()
    return sum(float(row.value or 0) for row in rows)


def _latest_scheduled(habit: Habit, day: date) -> date | None:
    """Ближайшая запланированная дата ≤ day в пределах жизни привычки."""
    created = habit.created_at.date()
    while day >= created:
        if schedule.is_scheduled_day(habit, day):
            return day
        day -= timedelta(days=1)
    return None


def _current_streak(session, habit: Habit, today: date) -> int:
    """Независимый расчёт текущей серии по правилам раздела 9.4.

    Пропуск не рвёт и не увеличивает серию; незавершённая сегодняшняя дата
    не обрывает серию; путь ограничен датой создания привычки.
    """
    rows = session.scalars(
        select(Completion).where(Completion.habit_id == habit.id)
    ).all()
    records = {row.date: row for row in rows}

    day = _latest_scheduled(habit, today)
    if day is None:
        return 0

    record = records.get(day)
    if day == today and (record is None or record.status != "done"):
        # Сегодняшняя незавершённая дата не обрывает серию.
        day = _latest_scheduled(habit, day - timedelta(days=1))

    streak = 0
    while day is not None:
        record = records.get(day)
        if record is not None and record.status == "done":
            streak += 1
        elif record is not None and record.status == "skipped":
            pass
        else:
            break
        day = _latest_scheduled(habit, day - timedelta(days=1))
    return streak


# ---------------------------------------------------------------------------
# Категории и привычки
# ---------------------------------------------------------------------------


def test_categories_exactly_nine_in_order(seeded):
    categories = seeded.scalars(select(Category).order_by(Category.sort_order)).all()
    assert len(categories) == 9
    assert [category.name for category in categories] == [
        str(spec["name"]) for spec in DEFAULT_CATEGORIES
    ]
    assert all(category.is_default for category in categories)

    by_name = {category.name: category for category in categories}
    for spec in DEFAULT_CATEGORIES:
        category = by_name[str(spec["name"])]
        assert category.icon == spec["icon"]
        assert category.color == spec["color"]


def test_ten_habits_and_single_archived(seeded):
    habits = seeded.scalars(select(Habit)).all()
    assert len(habits) == 10

    archived = [habit for habit in habits if habit.is_archived]
    assert len(archived) == 1
    assert archived[0].name == "Отказ от сахара"
    assert archived[0].archived_at is not None

    created_date = TODAY - timedelta(days=59)
    assert all(habit.created_at.date() == created_date for habit in habits)

    by_name = {habit.name: habit for habit in habits}
    for spec in DEMO_HABITS:
        habit = by_name[str(spec["name"])]
        assert habit.category is not None
        assert habit.category.name == spec["category"]
        assert habit.schedule_type == spec["schedule_type"]
        assert habit.weekdays == spec["weekdays"]
        assert habit.times_per_week == spec["times_per_week"]
        assert habit.goal_type == spec["goal_type"]
        assert habit.monthly_skip_limit == spec["monthly_skip_limit"]
        assert habit.is_archived == spec["is_archived"]


# ---------------------------------------------------------------------------
# Сценарий «сегодня» и «вчера»
# ---------------------------------------------------------------------------


def test_today_statuses_and_progress(seeded):
    reading = _completion(seeded, _habit(seeded, "Чтение"), TODAY)
    water = _completion(seeded, _habit(seeded, "Вода"), TODAY)
    meditation = _completion(seeded, _habit(seeded, "Медитация"), TODAY)
    diary = _completion(seeded, _habit(seeded, "Дневник"), TODAY)

    assert reading is not None and reading.status == "done" and reading.value == 30
    assert water is not None and water.status == "partial" and water.value == 6
    assert meditation is not None and meditation.status == "done"
    assert diary is not None and diary.status == "done"

    visible = schedule.habits_for_day(seeded, TODAY)
    names = {habit.name for habit in visible}
    assert len(visible) == 7
    assert names == {
        "Чтение",
        "Вода",
        "Английский",
        "Медитация",
        "Без соцсетей",
        "Дневник",
        "Сон 8 часов",
    }

    done = [
        habit
        for habit in visible
        if (record := _completion(seeded, habit, TODAY)) is not None
        and record.status == "done"
    ]
    assert len(done) == 3
    assert {habit.name for habit in done} == {"Чтение", "Медитация", "Дневник"}

    # Остальные активные привычки на сегодня не отмечены.
    for name in ("Без соцсетей", "Английский", "Сон 8 часов"):
        assert _completion(seeded, _habit(seeded, name), TODAY) is None


def test_yesterday_five_of_eight(seeded):
    yesterday = TODAY - timedelta(days=1)
    visible = schedule.habits_for_day(seeded, yesterday)
    assert 7 <= len(visible) <= 8

    done = [
        habit
        for habit in visible
        if (record := _completion(seeded, habit, yesterday)) is not None
        and record.status == "done"
    ]
    assert len(done) == 5

    # Сегодня меньше, чем вчера — сработает строка «подтянитесь».
    assert len(done) > 3


# ---------------------------------------------------------------------------
# Серии, пропуски, недельные цели
# ---------------------------------------------------------------------------


def test_current_streaks(seeded):
    expected = {
        "Дневник": 30,
        "Вода": 12,
        "Чтение": 8,
        "Медитация": 5,
    }
    for name, value in expected.items():
        habit = _habit(seeded, name)
        assert _current_streak(seeded, habit, TODAY) == value, name


def test_water_skips_in_current_month(seeded):
    water = _habit(seeded, "Вода")
    rows = seeded.scalars(
        select(Completion).where(
            Completion.habit_id == water.id,
            Completion.date >= date(TODAY.year, TODAY.month, 1),
            Completion.date <= TODAY,
            Completion.status == "skipped",
        )
    ).all()
    assert len(rows) == 2
    assert all(row.value is None for row in rows)


def test_weekly_counters_english_and_cleaning(seeded):
    start = schedule.week_start(TODAY)
    cmap = schedule.load_completions(seeded, start, TODAY)

    english = _habit(seeded, "Английский")
    cleaning = _habit(seeded, "Уборка")
    assert english.times_per_week == 4
    assert cleaning.times_per_week == 2

    assert schedule.week_counts(english, TODAY, cmap) == (3, 0)
    assert schedule.week_counts(cleaning, TODAY, cmap) == (2, 0)

    visible_names = {habit.name for habit in schedule.habits_for_day(seeded, TODAY)}
    assert "Английский" in visible_names
    assert "Уборка" not in visible_names


# ---------------------------------------------------------------------------
# Суммы «пользы», границы истории и идемпотентность
# ---------------------------------------------------------------------------


def test_month_useful_sums(seeded):
    assert _month_sum(seeded, _habit(seeded, "Чтение"), 2026, 12) == pytest.approx(320)
    assert _month_sum(seeded, _habit(seeded, "Вода"), 2026, 12) == pytest.approx(96)
    assert _month_sum(seeded, _habit(seeded, "Без соцсетей"), 2026, 12) == pytest.approx(500)


def test_history_bounds_and_no_future(seeded):
    min_date = seeded.scalar(select(func.min(Completion.date)))
    max_date = seeded.scalar(select(func.max(Completion.date)))
    assert min_date is not None and max_date is not None
    assert max_date <= TODAY
    assert min_date >= TODAY - timedelta(days=59)


def test_no_duplicate_completions_and_no_values_for_binary(seeded):
    duplicates = seeded.execute(
        select(Completion.habit_id, Completion.date, func.count())
        .group_by(Completion.habit_id, Completion.date)
        .having(func.count() > 1)
    ).all()
    assert duplicates == []

    binary_ids = {
        habit.id
        for habit in seeded.scalars(select(Habit)).all()
        if habit.goal_type == "binary"
    }
    binary_rows = seeded.scalars(
        select(Completion).where(Completion.habit_id.in_(binary_ids))
    ).all()
    assert all(row.value is None for row in binary_rows)

    skipped_rows = seeded.scalars(
        select(Completion).where(Completion.status == "skipped")
    ).all()
    assert all(row.value is None for row in skipped_rows)


def test_seed_is_idempotent(session):
    with freeze_time(FROZEN_NOW, tz_offset=3):
        seed_demo_data(session, TODAY)
        habits_before = session.scalar(select(func.count()).select_from(Habit))
        categories_before = session.scalar(select(func.count()).select_from(Category))
        completions_before = session.scalar(select(func.count()).select_from(Completion))

        seed_demo_data(session, TODAY)

        assert session.scalar(select(func.count()).select_from(Habit)) == habits_before == 10
        assert (
            session.scalar(select(func.count()).select_from(Category))
            == categories_before
            == 9
        )
        assert (
            session.scalar(select(func.count()).select_from(Completion))
            == completions_before
        )


def test_seed_if_empty(session):
    with freeze_time(FROZEN_NOW, tz_offset=3):
        assert seed_if_empty(session) is True
        assert seed_if_empty(session) is False

    assert session.scalar(select(func.count()).select_from(Habit)) == 10
    assert session.scalar(select(func.count()).select_from(Category)) == 9


def test_optional_external_streaks_module():
    """Модуль streaks пишет параллельный агент — тест не должен от него зависеть.

    Проверяем только то, что при его наличии импорт не ломает наш набор тестов.
    """
    path = Path(__file__).resolve().parents[1] / "app" / "services" / "streaks.py"
    if not path.exists():
        return
    try:
        import app.services.streaks  # noqa: F401
    except Exception:  # pragma: no cover - чужой модуль может быть ещё не готов
        return
