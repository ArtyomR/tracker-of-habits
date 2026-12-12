"""Генерация демонстрационных данных (раздел 12.2–12.3).

Модуль создаёт 9 категорий по умолчанию и 10 привычек с детерминированной
историей за последние 60 дней. Все даты считаются относительно ``today``,
поэтому демо всегда выглядит «свежим»: серии, пропуски и суммы за текущий
месяц пересобираются при каждом сбросе.
"""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import local_today
from ..db import Base
from ..models import Category, Completion, Habit

#: Детерминированный seed истории.
RANDOM_SEED = 42

#: Глубина истории в днях (включая сегодняшний день).
HISTORY_DAYS = 60

#: Девять категорий по умолчанию — ровно по таблице 12.2.
DEFAULT_CATEGORIES: list[dict[str, object]] = [
    {"name": "Здоровье", "icon": "❤️", "color": "#EF4444", "sort_order": 1},
    {"name": "Работа", "icon": "💼", "color": "#3B82F6", "sort_order": 2},
    {"name": "Образование", "icon": "📚", "color": "#6366F1", "sort_order": 3},
    {"name": "Спорт", "icon": "🏃", "color": "#F97316", "sort_order": 4},
    {"name": "Питание", "icon": "🥗", "color": "#10B981", "sort_order": 5},
    {"name": "Дом", "icon": "🏠", "color": "#F59E0B", "sort_order": 6},
    {"name": "Вредные привычки", "icon": "🚫", "color": "#F43F5E", "sort_order": 7},
    {"name": "Творчество", "icon": "🎨", "color": "#8B5CF6", "sort_order": 8},
    {"name": "Сон", "icon": "😴", "color": "#64748B", "sort_order": 9},
]

#: Десять демо-привычек — ровно по таблице 12.3.
DEMO_HABITS: list[dict[str, object]] = [
    {
        "name": "Чтение",
        "category": "Образование",
        "schedule_type": "daily",
        "weekdays": None,
        "times_per_week": None,
        "goal_type": "numeric",
        "target_value": 30.0,
        "unit": "страниц",
        "monthly_skip_limit": 2,
        "is_archived": False,
    },
    {
        "name": "Вода",
        "category": "Здоровье",
        "schedule_type": "daily",
        "weekdays": None,
        "times_per_week": None,
        "goal_type": "numeric",
        "target_value": 9.0,
        "unit": "стаканов",
        "monthly_skip_limit": 4,
        "is_archived": False,
    },
    {
        "name": "Зарядка",
        "category": "Спорт",
        "schedule_type": "weekdays",
        "weekdays": "1,3,5",
        "times_per_week": None,
        "goal_type": "binary",
        "target_value": None,
        "unit": None,
        "monthly_skip_limit": 2,
        "is_archived": False,
    },
    {
        "name": "Английский",
        "category": "Образование",
        "schedule_type": "times_per_week",
        "weekdays": None,
        "times_per_week": 4,
        "goal_type": "numeric",
        "target_value": 20.0,
        "unit": "минут",
        "monthly_skip_limit": 1,
        "is_archived": False,
    },
    {
        "name": "Медитация",
        "category": "Здоровье",
        "schedule_type": "daily",
        "weekdays": None,
        "times_per_week": None,
        "goal_type": "binary",
        "target_value": None,
        "unit": None,
        "monthly_skip_limit": 3,
        "is_archived": False,
    },
    {
        "name": "Без соцсетей",
        "category": "Вредные привычки",
        "schedule_type": "daily",
        "weekdays": None,
        "times_per_week": None,
        "goal_type": "numeric",
        "target_value": 45.0,
        "unit": "минут",
        "monthly_skip_limit": 2,
        "is_archived": False,
    },
    {
        "name": "Дневник",
        "category": "Творчество",
        "schedule_type": "daily",
        "weekdays": None,
        "times_per_week": None,
        "goal_type": "binary",
        "target_value": None,
        "unit": None,
        "monthly_skip_limit": 2,
        "is_archived": False,
    },
    {
        "name": "Уборка",
        "category": "Дом",
        "schedule_type": "times_per_week",
        "weekdays": None,
        "times_per_week": 2,
        "goal_type": "binary",
        "target_value": None,
        "unit": None,
        "monthly_skip_limit": 1,
        "is_archived": False,
    },
    {
        "name": "Сон 8 часов",
        "category": "Сон",
        "schedule_type": "daily",
        "weekdays": None,
        "times_per_week": None,
        "goal_type": "numeric",
        "target_value": 8.0,
        "unit": "часов",
        "monthly_skip_limit": 2,
        "is_archived": False,
    },
    {
        "name": "Отказ от сахара",
        "category": "Питание",
        "schedule_type": "daily",
        "weekdays": None,
        "times_per_week": None,
        "goal_type": "binary",
        "target_value": None,
        "unit": None,
        "monthly_skip_limit": 3,
        "is_archived": True,
    },
]

#: Визуальные настройки привычек (иконка, цвет, напоминание) — не влияют на логику.
_HABIT_STYLE: dict[str, dict[str, object]] = {
    "Чтение": {"icon": "📖", "color": "#6366F1", "reminder_time": time(20, 0)},
    "Вода": {"icon": "💧", "color": "#0EA5E9", "reminder_time": time(10, 0)},
    "Зарядка": {"icon": "🏃", "color": "#F97316", "reminder_time": time(7, 30)},
    "Английский": {"icon": "🗣️", "color": "#8B5CF6", "reminder_time": time(19, 0)},
    "Медитация": {"icon": "🧘", "color": "#14B8A6", "reminder_time": time(21, 0)},
    "Без соцсетей": {"icon": "📵", "color": "#F43F5E", "reminder_time": None},
    "Дневник": {"icon": "✍️", "color": "#8B5CF6", "reminder_time": time(22, 0)},
    "Уборка": {"icon": "🧹", "color": "#F59E0B", "reminder_time": None},
    "Сон 8 часов": {"icon": "😴", "color": "#64748B", "reminder_time": time(23, 0)},
    "Отказ от сахара": {"icon": "🍬", "color": "#10B981", "reminder_time": None},
}

#: Вероятность выполнить привычку в «случайной» части истории (0,75–0,95).
_DONE_PROBABILITY: dict[str, float] = {
    "Чтение": 0.90,
    "Вода": 0.85,
    "Зарядка": 0.80,
    "Медитация": 0.85,
    "Без соцсетей": 0.90,
    "Дневник": 0.85,
    "Сон 8 часов": 0.85,
}

#: Доля частичных значений среди невыполненных числовых отметок.
_PARTIAL_PROBABILITY = 0.08


def seed_demo_data(session: Session, today: date | None = None) -> None:
    """Создать категории и привычки с историей.

    Генерация детерминирована (``random.Random(42)``) и идемпотентна: если в
    таблице ``habits`` уже есть хотя бы одна запись, функция ничего не делает.
    """
    today = today or local_today()
    _seed(session, today)


def seed_if_empty(session: Session) -> bool:
    """Засеять пустую БД. Возвращает True, если данные были созданы."""
    if session.scalar(select(func.count()).select_from(Habit)) == 0:
        seed_demo_data(session)
        return True
    return False


def reset_demo_data(engine) -> None:
    """Полностью пересоздать схему и демо-данные."""
    from .. import models  # noqa: F401 — регистрирует таблицы в metadata

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = Session(bind=engine)
    try:
        seed_demo_data(session)
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Внутренняя реализация
# ---------------------------------------------------------------------------


def _seed(session: Session, today: date) -> None:
    """Основной сценарий сида для конкретной даты."""
    if session.scalar(select(func.count()).select_from(Habit)):
        return

    rng = random.Random(RANDOM_SEED)
    categories = _ensure_categories(session)
    created_date = today - timedelta(days=HISTORY_DAYS - 1)
    habits = _create_habits(session, categories, today, created_date)

    fixed = _fixed_history(today)
    completions: list[Completion] = []
    for spec in DEMO_HABITS:
        habit = habits[str(spec["name"])]
        records = _build_history(habit, today, created_date, rng, fixed.get(habit.name, {}))
        for day in sorted(records):
            status, value = records[day]
            completions.append(
                Completion(habit_id=habit.id, date=day, status=status, value=value)
            )

    session.add_all(completions)
    session.commit()


def _ensure_categories(session: Session) -> dict[str, Category]:
    """Создать недостающие категории по умолчанию и вернуть их по имени."""
    existing = {category.name: category for category in session.scalars(select(Category))}
    for spec in DEFAULT_CATEGORIES:
        name = str(spec["name"])
        category = existing.get(name)
        if category is None:
            category = Category(
                name=name,
                icon=str(spec["icon"]),
                color=str(spec["color"]),
                is_default=True,
                sort_order=int(spec["sort_order"]),
            )
            session.add(category)
            existing[name] = category
        else:
            # Не дублируем стартовые категории, но поддерживаем их порядок.
            category.is_default = True
            if not category.sort_order:
                category.sort_order = int(spec["sort_order"])
    session.flush()
    return existing


def _create_habits(
    session: Session,
    categories: dict[str, Category],
    today: date,
    created_date: date,
) -> dict[str, Habit]:
    """Создать 10 привычек и вернуть их по имени."""
    created_at = datetime.combine(created_date, time(8, 0))
    result: dict[str, Habit] = {}
    for spec in DEMO_HABITS:
        name = str(spec["name"])
        style = _HABIT_STYLE[name]
        is_archived = bool(spec["is_archived"])
        archived_at = None
        if is_archived:
            archived_at = datetime.combine(today - timedelta(days=4), time(20, 0))
        habit = Habit(
            name=name,
            category_id=categories[str(spec["category"])].id,
            icon=str(style["icon"]),
            color=str(style["color"]),
            schedule_type=str(spec["schedule_type"]),
            weekdays=spec["weekdays"],  # type: ignore[arg-type]
            times_per_week=spec["times_per_week"],  # type: ignore[arg-type]
            goal_type=str(spec["goal_type"]),
            target_value=spec["target_value"],  # type: ignore[arg-type]
            unit=spec["unit"],  # type: ignore[arg-type]
            reminder_time=style["reminder_time"],  # type: ignore[arg-type]
            monthly_skip_limit=int(spec["monthly_skip_limit"]),
            is_archived=is_archived,
            archived_at=archived_at,
            created_at=created_at,
            updated_at=created_at,
        )
        session.add(habit)
        result[name] = habit
    session.flush()
    return result


def _fixed_history(
    today: date,
) -> dict[str, dict[date, tuple[str, float | None] | None]]:
    """Жёстко заданные отметки, из которых складывается сценарий 12.3.

    Ключ — дата, значение — ``(status, value)``; ``None`` означает «записи нет»
    и защищает нужный разрыв серии от случайной генерации.
    """

    def offset(days: int) -> date:
        return today - timedelta(days=days)

    # Чтение: 8 дней подряд (сегодня + 7 предыдущих), сумма за декабрь = 320.
    reading: dict[date, tuple[str, float | None] | None] = {
        offset(0): ("done", 30.0),
        offset(8): None,
        offset(9): ("done", 30.0),
        offset(10): ("done", 30.0),
        offset(11): ("partial", 20.0),
    }
    for days in range(1, 8):
        reading[offset(days)] = ("done", 30.0)

    # Вода: сегодня 6 из 9; 12 выполненных дней подряд, 2 пропуска в текущем
    # месяце не рвут серию; сумма за декабрь = 96 стаканов.
    water: dict[date, tuple[str, float | None] | None] = {offset(0): ("partial", 6.0)}
    for days in range(1, 10):
        water[offset(days)] = ("done", 10.0)
    water[offset(10)] = ("skipped", None)
    water[offset(11)] = ("skipped", None)
    for days in range(12, 15):
        water[offset(days)] = ("done", 10.0)
    water[offset(15)] = None

    # Дневник: 30 дней подряд.
    diary: dict[date, tuple[str, float | None] | None] = {offset(0): ("done", None)}
    for days in range(1, 30):
        diary[offset(days)] = ("done", None)
    diary[offset(30)] = None

    # Медитация: 5 дней подряд.
    meditation: dict[date, tuple[str, float | None] | None] = {offset(0): ("done", None)}
    for days in range(1, 5):
        meditation[offset(days)] = ("done", None)
    meditation[offset(5)] = None

    # Сон: вчера выполнено (для сценария «5 из 8»), сегодня — ещё нет.
    sleep: dict[date, tuple[str, float | None] | None] = {
        offset(0): None,
        offset(1): ("done", 8.0),
    }

    # Без соцсетей: 10 дней по 50 минут = 500 минут за месяц.
    social: dict[date, tuple[str, float | None] | None] = {
        offset(0): None,
        offset(1): None,
    }
    for days in range(2, 12):
        social[offset(days)] = ("done", 50.0)

    # Зарядка: вчера (пятница) не отмечена — иначе «вчера» будет 6 из 8.
    charge: dict[date, tuple[str, float | None] | None] = {offset(1): None}

    # Английский: текущая неделя 3 из 4 — привычка видна в «Сегодня».
    english: dict[date, tuple[str, float | None] | None] = {
        offset(5): ("done", 22.0),  # понедельник
        offset(4): ("done", 20.0),  # вторник
        offset(3): ("done", 25.0),  # среда
        offset(2): None,
        offset(1): None,
        offset(0): None,
    }

    # Уборка: текущая неделя 2 из 2 — привычка скрыта в «Сегодня».
    cleaning: dict[date, tuple[str, float | None] | None] = {
        offset(5): ("done", None),
        offset(3): ("done", None),
        offset(4): None,
        offset(2): None,
        offset(1): None,
        offset(0): None,
    }

    return {
        "Чтение": reading,
        "Вода": water,
        "Зарядка": charge,
        "Английский": english,
        "Медитация": meditation,
        "Без соцсетей": social,
        "Дневник": diary,
        "Уборка": cleaning,
        "Сон 8 часов": sleep,
    }


def _build_history(
    habit: Habit,
    today: date,
    created_date: date,
    rng: random.Random,
    fixed: dict[date, tuple[str, float | None] | None],
) -> dict[date, tuple[str, float | None]]:
    """Собрать историю привычки: случайная часть + жёсткие отметки."""
    if habit.schedule_type == "times_per_week":
        records = _weekly_history(habit, today, created_date, rng)
    else:
        records = _random_daily_history(habit, today, created_date, rng, set(fixed))

    for day, spec in fixed.items():
        if spec is None:
            records.pop(day, None)
        else:
            records[day] = spec

    # Архивная привычка не получает отметок после даты архивации.
    if habit.is_archived and habit.archived_at is not None:
        archive_day = habit.archived_at.date()
        records = {day: record for day, record in records.items() if day <= archive_day}
    return records


def _random_daily_history(
    habit: Habit,
    today: date,
    created_date: date,
    rng: random.Random,
    fixed_days: set[date],
) -> dict[date, tuple[str, float | None]]:
    """Псевдослучайная история для daily/weekdays-привычек."""
    probability = _DONE_PROBABILITY.get(habit.name, 0.85)
    records: dict[date, tuple[str, float | None]] = {}
    for days_ago in range(HISTORY_DAYS):
        day = today - timedelta(days=days_ago)
        if day < created_date or day in fixed_days:
            continue
        if not _is_scheduled(habit, day):
            continue
        roll = rng.random()
        if roll < probability:
            records[day] = ("done", _random_done_value(habit, rng))
        elif habit.is_numeric and roll < probability + _PARTIAL_PROBABILITY:
            records[day] = ("partial", _partial_value(habit))
    return records


def _weekly_history(
    habit: Habit,
    today: date,
    created_date: date,
    rng: random.Random,
) -> dict[date, tuple[str, float | None]]:
    """История для привычек «N раз в неделю»: не больше цели за неделю."""
    goal = int(habit.times_per_week or 1)
    records: dict[date, tuple[str, float | None]] = {}
    current_monday = today - timedelta(days=today.weekday())
    monday = created_date - timedelta(days=created_date.weekday())
    while monday < current_monday:
        week_days = [
            monday + timedelta(days=index)
            for index in range(7)
            if created_date <= monday + timedelta(days=index) <= today
        ]
        if week_days:
            count = goal if rng.random() < 0.80 else max(1, goal - 1)
            count = min(count, len(week_days))
            for day in rng.sample(week_days, count):
                records[day] = ("done", _random_done_value(habit, rng))
        monday += timedelta(days=7)
    return records


def _is_scheduled(habit: Habit, day: date) -> bool:
    """Лёгкая копия правила из schedule.py без циклического импорта."""
    if habit.schedule_type == "weekdays":
        return day.isoweekday() in habit.weekdays_list
    return True


def _random_done_value(habit: Habit, rng: random.Random) -> float | None:
    """Значение выполненной отметки: для бинарных — None."""
    if not habit.is_numeric:
        return None
    target = float(habit.target_value or 1)
    # Небольшой разброс вокруг цели, но не ниже неё.
    return target + rng.choice([0.0, 0.0, 1.0, 2.0])


def _partial_value(habit: Habit) -> float | None:
    """Половина цели для частичной отметки числовой привычки."""
    if not habit.is_numeric:
        return None
    return round(float(habit.target_value or 1) * 0.5, 1)
