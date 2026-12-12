"""Запуск демо-данных из командной строки (раздел 13.2).

Использование::

    python seed.py          # создать схему и засеять пустую БД
    python seed.py --reset  # полностью сбросить данные и засеять заново
"""
from __future__ import annotations

import argparse

from sqlalchemy import func, select

from app.db import SessionLocal, engine, init_db
from app.models import Habit
from app.services.demo import reset_demo_data, seed_if_empty


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Генерация демонстрационных данных трекера привычек"
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="удалить текущие данные и создать демо-набор заново",
    )
    args = parser.parse_args()

    if args.reset:
        reset_demo_data(engine)
        print(
            "Демо-данные сброшены и созданы заново: "
            "9 категорий, 10 привычек, история за 60 дней."
        )
        return

    init_db()
    with SessionLocal() as session:
        created = seed_if_empty(session)
        if created:
            print(
                "Демо-данные созданы: "
                "9 категорий, 10 привычек, история за 60 дней."
            )
        else:
            count = session.scalar(select(func.count()).select_from(Habit)) or 0
            print(
                f"База уже заполнена ({count} привычек) — сид пропущен. "
                "Для полного сброса выполните: python seed.py --reset"
            )


if __name__ == "__main__":
    main()
