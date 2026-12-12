"""Настройки приложения из переменных окружения (раздел 13.1)."""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    def __init__(self) -> None:
        self.app_env: str = os.getenv("APP_ENV", "development")
        self.timezone: str = os.getenv("APP_TIMEZONE", "Europe/Moscow")
        self.database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
        self.port: int = int(os.getenv("PORT", "8000"))
        self.demo_reset_token: str = os.getenv("DEMO_RESET_TOKEN", "")
        self.seed_on_start: bool = _env_bool("SEED_ON_START", True)
        self.base_url: str = os.getenv("BASE_URL", "").rstrip("/")
        self.title: str = "Трекер привычек"
        try:
            self.tz: ZoneInfo | timezone = ZoneInfo(self.timezone)
        except Exception:  # нет tzdata — не падаем, работаем по UTC+3
            self.tz = timezone(timedelta(hours=3))

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}


settings = Settings()


def local_now() -> datetime:
    return datetime.now(settings.tz)


def local_today() -> date:
    return local_now().date()


def to_local(day: date) -> datetime:
    """Полночь локальной таймзоны для даты."""
    return datetime(day.year, day.month, day.day, tzinfo=settings.tz)
