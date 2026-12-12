"""Общие фикстуры тестов: изолированная SQLite-БД и фабрики данных."""
from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite:///./data/test_suite.db")
os.environ.setdefault("SEED_ON_START", "false")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.db import Base  # noqa: E402
from app.models import Category, Completion, Habit  # noqa: E402


@pytest.fixture()
def session(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    db = factory()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def make_habit(session):
    def _make(
        name: str = "Тестовая привычка",
        *,
        schedule_type: str = "daily",
        weekdays: str | None = None,
        times_per_week: int | None = None,
        goal_type: str = "binary",
        target_value: float | None = None,
        unit: str | None = None,
        monthly_skip_limit: int = 2,
        is_archived: bool = False,
        created_days_ago: int = 30,
        created_on: date | None = None,
        category_id: int | None = None,
        color: str = "#6366F1",
        icon: str = "✅",
    ) -> Habit:
        if created_on is not None:
            created_at = datetime.combine(created_on, datetime.min.time())
        else:
            created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
                days=created_days_ago
            )
        habit = Habit(
            name=name,
            schedule_type=schedule_type,
            weekdays=weekdays,
            times_per_week=times_per_week,
            goal_type=goal_type,
            target_value=target_value,
            unit=unit,
            monthly_skip_limit=monthly_skip_limit,
            is_archived=is_archived,
            created_at=created_at,
            category_id=category_id,
            color=color,
            icon=icon,
        )
        session.add(habit)
        session.commit()
        session.refresh(habit)
        return habit

    return _make


@pytest.fixture()
def make_completion(session):
    def _make(habit: Habit, day: date, status: str = "done", value: float | None = None) -> Completion:
        if status == "skipped":
            value = None
        elif status == "done" and value is None and habit.goal_type == "numeric":
            value = habit.target_value
        record = Completion(habit_id=habit.id, date=day, status=status, value=value)
        session.add(record)
        session.commit()
        session.refresh(record)
        return record

    return _make


@pytest.fixture()
def make_category(session):
    def _make(name: str = "Тест", icon: str = "📁", color: str = "#6366F1") -> Category:
        category = Category(name=name, icon=icon, color=color)
        session.add(category)
        session.commit()
        session.refresh(category)
        return category

    return _make


@pytest.fixture()
def client(session):
    """TestClient с подменой зависимости БД на изолированную сессию.

    Контекстный менеджер намеренно не используется: lifespan (init_db/seed)
    не должен трогать рабочую базу во время тестов.
    """
    from fastapi.testclient import TestClient

    from app.db import get_db
    from app.main import app

    def _override_db():
        yield session

    app.dependency_overrides[get_db] = _override_db
    test_client = TestClient(app, base_url="http://testserver")
    try:
        yield test_client
    finally:
        test_client.close()
        app.dependency_overrides.clear()
