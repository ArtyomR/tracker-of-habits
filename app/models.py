"""SQLAlchemy-модели (раздел 10)."""
from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .utils import fmt_number, plural, utcnow

SHORT_WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    icon: Mapped[str] = mapped_column(String(32), nullable=False, default="📁")
    color: Mapped[str] = mapped_column(String(7), nullable=False, default="#6366F1")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    habits: Mapped[list["Habit"]] = relationship(back_populates="category")

    @property
    def soft_color(self) -> str:
        return f"{self.color}1F"

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Category {self.name}>"


class Habit(Base):
    __tablename__ = "habits"
    __table_args__ = (
        CheckConstraint("monthly_skip_limit >= 0 AND monthly_skip_limit <= 31", name="ck_habits_skip_limit"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    icon: Mapped[str] = mapped_column(String(32), nullable=False, default="✅")
    color: Mapped[str] = mapped_column(String(7), nullable=False, default="#6366F1")

    schedule_type: Mapped[str] = mapped_column(String(20), nullable=False, default="daily")
    weekdays: Mapped[str | None] = mapped_column(String(20), nullable=True)
    times_per_week: Mapped[int | None] = mapped_column(Integer, nullable=True)

    goal_type: Mapped[str] = mapped_column(String(10), nullable=False, default="binary")
    target_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)

    reminder_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    monthly_skip_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=2)

    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    category: Mapped[Category | None] = relationship(back_populates="habits")
    completions: Mapped[list["Completion"]] = relationship(
        back_populates="habit",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Completion.date",
    )

    # --- удобные свойства для шаблонов -------------------------------------

    @property
    def is_numeric(self) -> bool:
        return self.goal_type == "numeric"

    @property
    def weekdays_list(self) -> list[int]:
        if not self.weekdays:
            return []
        result = []
        for chunk in self.weekdays.split(","):
            chunk = chunk.strip()
            if chunk.isdigit():
                result.append(int(chunk))
        return sorted(set(result))

    @property
    def schedule_label(self) -> str:
        if self.schedule_type == "weekdays":
            days = self.weekdays_list
            if days:
                return ", ".join(SHORT_WEEKDAYS[d - 1] for d in days)
            return "По дням недели"
        if self.schedule_type == "times_per_week":
            n = self.times_per_week or 1
            return f"{n} {plural(n, 'раз', 'раза', 'раз')} в неделю"
        return "Ежедневно"

    @property
    def goal_label(self) -> str:
        if not self.is_numeric:
            return "Просто отметить"
        value = fmt_number(self.target_value)
        unit = (self.unit or "").strip()
        return f"{value} {unit}".strip()

    @property
    def target_label(self) -> str:
        if not self.is_numeric:
            return ""
        return f"{fmt_number(self.target_value)} {(self.unit or '').strip()}".strip()

    @property
    def soft_color(self) -> str:
        return f"{self.color}1F"

    @property
    def reminder_label(self) -> str:
        return self.reminder_time.strftime("%H:%M") if self.reminder_time else ""

    @property
    def created_date(self) -> date:
        return self.created_at.date()

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Habit {self.id} {self.name}>"


class Completion(Base):
    __tablename__ = "completions"
    __table_args__ = (
        UniqueConstraint("habit_id", "date", name="uq_completions_habit_date"),
        Index("ix_completions_habit_date", "habit_id", "date"),
        Index("ix_completions_date", "date"),
        CheckConstraint("value IS NULL OR value >= 0", name="ck_completions_value_nonneg"),
        CheckConstraint(
            "status <> 'skipped' OR value IS NULL", name="ck_completions_skipped_no_value"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    habit_id: Mapped[int] = mapped_column(
        ForeignKey("habits.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    habit: Mapped[Habit] = relationship(back_populates="completions")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Completion {self.habit_id} {self.date} {self.status}>"
