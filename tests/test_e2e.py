"""Сквозные HTTP-тесты: healthcheck, 404, валидация, полный жизненный цикл
привычки, PWA-статика и правка прошлого дня (spec.md 14.1 п. 10–14, PLAN Этап 4).

Страницы статистики (/stats, /stats/habits/{id}) сознательно не проверяются:
они создаются параллельной задачей.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import func, select

from app.config import local_today
from app.models import Category, Completion, Habit


def _today() -> date:
    """«Сегодня» по часам машины; сервер считает Europe/Moscow (см. spec 12.4)."""
    return date.today()


def _days_ago(n: int) -> date:
    return date.today() - timedelta(days=n)


def _skip_days() -> list[date]:
    """Три различные даты внутри одного календарного месяца (для лимита пропусков).

    Около начала месяца «today-2» попадает в предыдущий месяц — тогда берём
    последние три дня предыдущего месяца, чтобы лимит списывался корректно.
    """
    today = date.today()
    days = [today - timedelta(days=i) for i in range(3)]
    if days[-1].month == today.month and days[-1].year == today.year:
        return days
    first_of_month = today.replace(day=1)
    return [first_of_month - timedelta(days=i) for i in (3, 2, 1)]


# ---------------------------------------------------------------------------
# 14.1 п. 14: healthcheck
# ---------------------------------------------------------------------------


def test_healthz_returns_ok_with_server_date(client):
    response = client.get("/healthz")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    # Роутер отдаёт локальную дату сервера (app.config.local_today).
    assert data["date"] == local_today().isoformat()


# ---------------------------------------------------------------------------
# 14.1 п. 14: 404 для неизвестных маршрутов и отсутствующих привычек
# ---------------------------------------------------------------------------


def test_unknown_route_with_html_accept_renders_404_page(client):
    response = client.get(
        "/nonexistent-route", headers={"accept": "text/html"}, follow_redirects=False
    )

    assert response.status_code == 404
    assert "Страница не найдена" in response.text
    assert "В трекер" in response.text


def test_unknown_route_without_html_accept_returns_json_404(client):
    response = client.get("/nonexistent-route.json")

    assert response.status_code == 404
    assert "detail" in response.json()
    assert "Страница не найдена" not in response.text


def test_edit_page_for_missing_habit_returns_404(client):
    response = client.get("/habits/999999/edit")

    assert response.status_code == 404
    assert response.json()["detail"] == "Привычка не найдена"


# ---------------------------------------------------------------------------
# 14.1 п. 12: валидация форм
# ---------------------------------------------------------------------------


def test_create_habit_with_empty_name_returns_form_with_error(client, session):
    response = client.post(
        "/habits",
        data={"name": "", "icon": "✅", "color": "#6366F1"},
        follow_redirects=False,
    )

    assert response.status_code == 422
    assert "Введите название от 1 до 80 символов" in response.text
    assert "Проверьте поля формы." in response.text
    session.expire_all()
    assert session.scalar(select(func.count(Habit.id))) == 0


def test_create_numeric_habit_with_zero_target_returns_error(client, session):
    response = client.post(
        "/habits",
        data={
            "name": "Вода",
            "goal_type": "numeric",
            "target_value": "0",
            "unit": "стаканов",
        },
        follow_redirects=False,
    )

    assert response.status_code == 422
    assert "Цель должна быть больше 0" in response.text
    session.expire_all()
    assert session.scalar(select(func.count(Habit.id))) == 0


def test_create_category_with_duplicate_name_returns_error(client, session, make_category):
    make_category(name="Работа", icon="💼")

    response = client.post(
        "/categories",
        data={"name": "Работа", "icon": "💼", "color": "#0EA5E9"},
        follow_redirects=False,
    )

    assert response.status_code == 422
    assert "Категория с таким названием уже есть" in response.text
    session.expire_all()
    assert session.scalar(select(func.count(Category.id))) == 1


# ---------------------------------------------------------------------------
# 14.1 п. 11, 12, 13: полный жизненный цикл привычки через HTTP
# ---------------------------------------------------------------------------


def test_habit_created_via_form_appears_today_and_toggle_writes_mark(
    client, session
):
    """а) создание → 303 на /today с тостом; б) видна в «Сегодня»; в) toggle."""
    response = client.post(
        "/habits",
        data={
            "name": "Пить воду",
            "icon": "💧",
            "color": "#0EA5E9",
            "schedule_type": "daily",
            "goal_type": "binary",
            "monthly_skip_limit": "2",
        },
        follow_redirects=False,
    )

    # Daily-привычка запланирована на сегодня → редирект на «Сегодня» с тостом.
    assert response.status_code == 303
    assert response.headers["location"] == "/today?toast=created"

    session.expire_all()
    habit = session.scalar(select(Habit).where(Habit.name == "Пить воду"))
    assert habit is not None
    assert habit.is_archived is False
    assert habit.goal_type == "binary"

    followed = client.get("/today?toast=created")
    assert followed.status_code == 200
    assert "Пить воду" in followed.text
    assert "Привычка создана" in followed.text

    toggle = client.post(
        "/completions/toggle",
        data={"habit_id": str(habit.id), "date": _today().isoformat()},
        follow_redirects=False,
    )
    assert toggle.status_code == 303

    session.expire_all()
    marks = session.scalars(
        select(Completion).where(Completion.habit_id == habit.id)
    ).all()
    assert len(marks) == 1
    assert marks[0].status == "done"
    assert marks[0].date == _today()


def test_archive_hides_from_today_but_stays_in_archive_list(client, session, make_habit):
    """г) архив: флаг в БД, исчезновение из «Сегодня», наличие в архиве."""
    habit = make_habit("Бегать по утрам")
    assert "Бегать по утрам" in client.get("/today").text

    response = client.post(
        f"/habits/{habit.id}/archive",
        data={"next": "/today"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/today?toast=archived"

    session.expire_all()
    assert session.get(Habit, habit.id).is_archived is True

    assert "Бегать по утрам" not in client.get("/today").text
    archived = client.get("/habits?status=archived")
    assert archived.status_code == 200
    assert "Бегать по утрам" in archived.text


def test_unarchive_returns_habit_to_active_list(client, session, make_habit):
    """д) разархивирование возвращает привычку."""
    habit = make_habit("Медитация", is_archived=True)

    response = client.post(
        f"/habits/{habit.id}/unarchive",
        data={"next": "/habits"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/habits?toast=restored"

    session.expire_all()
    restored = session.get(Habit, habit.id)
    assert restored.is_archived is False
    assert restored.archived_at is None
    assert "Медитация" in client.get("/habits").text


def test_delete_removes_habit_and_all_completions(
    client, session, make_habit, make_completion
):
    """е) удаление: 303, привычка и все её отметки стёрты из БД."""
    habit = make_habit("Сахар по вечерам", created_days_ago=20)
    make_completion(habit, _days_ago(1), "done")
    make_completion(habit, _days_ago(2), "skipped")
    assert (
        session.scalar(
            select(func.count(Completion.id)).where(Completion.habit_id == habit.id)
        )
        == 2
    )

    response = client.post(
        f"/habits/{habit.id}/delete",
        data={"next": "/habits"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/habits?toast=deleted"

    session.expire_all()
    assert session.get(Habit, habit.id) is None
    assert (
        session.scalar(
            select(func.count(Completion.id)).where(Completion.habit_id == habit.id)
        )
        == 0
    )
    assert "Сахар по вечерам" not in client.get("/habits").text


def test_skip_limit_exhausts_after_two_and_blocks_third(client, session, make_habit):
    """ж) лимит пропусков: два пропуска списываются, третий блокируется."""
    habit = make_habit("Без сахара", monthly_skip_limit=2, created_days_ago=60)
    day1, day2, day3 = _skip_days()

    first = client.post(
        "/completions/skip",
        data={"habit_id": str(habit.id), "date": day1.isoformat()},
        follow_redirects=False,
    )
    second = client.post(
        "/completions/skip",
        data={"habit_id": str(habit.id), "date": day2.isoformat()},
        follow_redirects=False,
    )
    assert first.status_code == 303
    assert second.status_code == 303
    assert "toast=" not in first.headers["location"]
    assert "toast=" not in second.headers["location"]

    session.expire_all()
    skipped = session.scalars(
        select(Completion).where(
            Completion.habit_id == habit.id, Completion.status == "skipped"
        )
    ).all()
    assert len(skipped) == 2

    third = client.post(
        "/completions/skip",
        data={"habit_id": str(habit.id), "date": day3.isoformat()},
        follow_redirects=False,
    )
    # Лимит исчерпан: запись не создаётся, fallback получает тост skip-limit.
    assert third.status_code == 303
    assert "toast=skip-limit" in third.headers["location"]

    session.expire_all()
    assert (
        session.scalar(
            select(func.count(Completion.id)).where(
                Completion.habit_id == habit.id, Completion.status == "skipped"
            )
        )
        == 2
    )

    followed = client.get(third.headers["location"])
    assert followed.status_code == 200
    assert "Лимит пропусков исчерпан" in followed.text


def test_numeric_value_below_target_is_partial_and_target_is_done(
    client, session, make_habit
):
    """з) числовая цель: ниже цели → partial, ≥ цели → done."""
    habit = make_habit(
        "Читать страницы",
        goal_type="numeric",
        target_value=10,
        unit="страниц",
        created_days_ago=10,
    )
    day = _days_ago(1)

    below = client.post(
        "/completions/value",
        data={"habit_id": str(habit.id), "date": day.isoformat(), "value": "4"},
        follow_redirects=False,
    )
    assert below.status_code == 303
    session.expire_all()
    record = session.scalar(
        select(Completion).where(Completion.habit_id == habit.id)
    )
    assert record is not None
    assert record.status == "partial"
    assert record.value == 4

    full = client.post(
        "/completions/value",
        data={"habit_id": str(habit.id), "date": day.isoformat(), "value": "12"},
        follow_redirects=False,
    )
    assert full.status_code == 303
    session.expire_all()
    record = session.scalar(
        select(Completion).where(Completion.habit_id == habit.id)
    )
    assert record.status == "done"
    assert record.value == 12


# ---------------------------------------------------------------------------
# 14.1 п. 14 + раздел 6: PWA-статика
# ---------------------------------------------------------------------------


def test_manifest_webmanifest_is_served(client):
    response = client.get("/manifest.webmanifest")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    assert "Трекер привычек" in response.text


def test_service_worker_is_served_as_javascript(client):
    response = client.get("/sw.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/javascript")
    assert response.headers.get("cache-control") == "no-cache"


# ---------------------------------------------------------------------------
# Страницы-заглушки: целостность основных маршрутов
# ---------------------------------------------------------------------------


def test_landing_page_shows_hero_title(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "Дисциплина начинается с одной привычки" in response.text


def test_core_pages_return_200(client):
    for url in ("/today", "/habits", "/categories", "/calendar"):
        response = client.get(url)
        assert response.status_code == 200, url


# ---------------------------------------------------------------------------
# 14.1 п. 10: правка прошлого дня меняет серию и теплокарту
# ---------------------------------------------------------------------------


def test_toggling_past_day_changes_streak_on_today(client, session, make_habit, make_completion):
    habit = make_habit("Чтение", created_days_ago=5)
    make_completion(habit, _days_ago(2), "done")
    make_completion(habit, _days_ago(1), "done")

    before = client.get("/today")
    assert before.status_code == 200
    assert 'title="2 дня подряд"' in before.text

    past_day = _days_ago(3)
    marked = client.post(
        "/completions/toggle",
        data={"habit_id": str(habit.id), "date": past_day.isoformat()},
        follow_redirects=False,
    )
    assert marked.status_code == 303

    grown = client.get("/today")
    assert 'title="3 дня подряд"' in grown.text

    # Снятие отметки за прошлый день возвращает серию к прежнему значению.
    cleared = client.post(
        "/completions/toggle",
        data={"habit_id": str(habit.id), "date": past_day.isoformat()},
        follow_redirects=False,
    )
    assert cleared.status_code == 303

    shrunk = client.get("/today")
    assert 'title="2 дня подряд"' in shrunk.text


def test_past_day_toggle_reflected_in_calendar_heatmap(client, session, make_habit):
    habit = make_habit("Зарядка", created_days_ago=10)
    past_day = _days_ago(2)
    month_key = past_day.strftime("%Y-%m")
    url = f"/calendar?month={month_key}&date={past_day.isoformat()}"

    empty = client.get(url)
    assert empty.status_code == 200
    assert "calendar-cell level-4" not in empty.text

    marked = client.post(
        "/completions/toggle",
        data={"habit_id": str(habit.id), "date": past_day.isoformat()},
        follow_redirects=False,
    )
    assert marked.status_code == 303

    filled = client.get(url)
    assert filled.status_code == 200
    # Единственная выполненная привычка закрашивает день на максимум (level-4).
    assert "calendar-cell level-4" in filled.text
    assert re.search(r"calendar-cell level-[1-4]", filled.text) is not None
