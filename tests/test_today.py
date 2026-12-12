"""Экран «Сегодня»: прогресс, группы, навигация и состояния (раздел 8.2)."""
from __future__ import annotations

from datetime import date

from freezegun import freeze_time

# 07:00 UTC = 10:00 по Москве — проверяем утреннее приветствие.
FROZEN_NOW = "2026-12-12 07:00:00"
TODAY = date(2026, 12, 12)
YESTERDAY = date(2026, 12, 11)


@freeze_time(FROZEN_NOW)
def test_empty_today_shows_greeting_date_and_empty_state(client):
    response = client.get("/today")

    assert response.status_code == 200
    html = response.text
    assert "Доброе утро!" in html
    assert "Суббота, 12 декабря 2026" in html
    assert "Пока нет привычек. Добавьте первую — и начнём" in html
    assert "+ Привычка" in html
    assert 'href="/habits/new"' in html
    assert "Лучше, чем вчера" not in html
    assert "Статистика в виде пользы" not in html
    # Стрелка в будущее недоступна.
    assert 'aria-disabled="true"' in html


@freeze_time(FROZEN_NOW)
def test_today_groups_by_category_and_renders_controls(
    client, make_habit, make_completion, make_category
):
    health = make_category(name="Здоровье", icon="❤️", color="#10B981")
    water = make_habit(
        "Вода",
        category_id=health.id,
        goal_type="numeric",
        target_value=9,
        unit="стаканов",
        monthly_skip_limit=2,
        created_on=date(2026, 11, 1),
    )
    reading = make_habit(
        "Чтение",
        created_on=date(2026, 11, 1),
    )
    make_completion(water, TODAY, "partial", value=6)
    make_completion(reading, TODAY, "done")

    html = client.get("/today").text

    assert "Здоровье" in html
    assert "Без категории" in html
    assert "Вода" in html
    assert "Чтение" in html
    assert "Выполнено 1 из 2" in html
    assert "50%" in html
    assert "Частично: 6 из 9 стаканов" in html
    assert "step=\"0.5\"" in html
    assert 'action="/completions/value"' in html
    assert 'action="/completions/toggle"' in html
    assert 'action="/completions/skip"' in html
    assert 'hx-post="/completions/toggle"' in html
    assert 'hx-post="/completions/value"' in html
    assert f'id="habit-row-{water.id}"' in html
    assert f'id="habit-row-{reading.id}"' in html
    assert "Осталось 2 пропуска в этом месяце" in html
    assert "🔥 1" in html
    assert "is-done" in html


@freeze_time(FROZEN_NOW)
def test_times_per_week_habit_shows_week_progress(
    client, make_habit, make_completion
):
    habit = make_habit(
        "Бассейн",
        schedule_type="times_per_week",
        times_per_week=3,
        created_on=date(2026, 11, 1),
    )
    make_completion(habit, date(2026, 12, 7), "done")
    make_completion(habit, date(2026, 12, 8), "done")

    html = client.get("/today").text

    assert "Бассейн" in html
    assert "2/3 на неделе" in html


@freeze_time(FROZEN_NOW)
def test_past_day_has_badge_and_hides_insights_but_allows_editing(
    client, make_habit, make_completion
):
    habit = make_habit("Медитация", created_on=date(2026, 11, 1))
    make_completion(habit, YESTERDAY, "done")

    response = client.get(f"/today?date={YESTERDAY.isoformat()}")

    assert response.status_code == 200
    html = response.text
    assert "Прошлый день" in html
    assert "Пятница, 11 декабря 2026" in html
    assert "Выполнено 1 из 1" in html
    assert "Лучше, чем вчера" not in html
    assert 'href="/today?date=2026-12-10"' in html
    assert 'href="/today?date=2026-12-12"' in html
    assert 'action="/completions/toggle"' in html
    assert "Медитация" in html


@freeze_time(FROZEN_NOW)
def test_no_habits_for_selected_day_has_dedicated_empty_state(
    client, make_habit
):
    make_habit("Новая", created_on=TODAY)

    html = client.get(f"/today?date={YESTERDAY.isoformat()}").text

    assert "На этот день привычек нет" in html
    assert "Пока нет привычек. Добавьте первую — и начнём" not in html


@freeze_time(FROZEN_NOW)
def test_all_done_shows_exact_success_message(client, make_habit, make_completion):
    habit = make_habit("Зарядка", created_on=date(2026, 11, 1))
    make_completion(habit, TODAY, "done")

    html = client.get("/today").text

    assert "Все привычки выполнены. Отличный день!" in html
    assert "100%" in html


@freeze_time(FROZEN_NOW)
def test_skip_limit_is_disabled_with_explanation(
    client, make_habit, make_completion
):
    habit = make_habit(
        "Без сахара",
        monthly_skip_limit=1,
        created_on=date(2026, 11, 1),
    )
    make_completion(habit, date(2026, 12, 1), "skipped")

    html = client.get("/today").text

    assert "Осталось 0 пропусков в этом месяце" in html
    assert 'title="Лимит пропусков исчерпан"' in html
    assert "disabled" in html


@freeze_time(FROZEN_NOW)
def test_insights_and_useful_cards_are_rendered_for_today(
    client, make_habit, make_completion
):
    habit = make_habit(
        "Чтение",
        goal_type="numeric",
        target_value=320,
        unit="страниц",
        created_on=date(2026, 11, 1),
    )
    make_completion(habit, TODAY, "done", value=320)

    html = client.get("/today").text

    assert "Лучше, чем вчера" in html
    assert "Статистика в виде пользы" in html
    assert "За месяц вы прочитали 320 страниц" in html
    assert "За декабрь" in html


@freeze_time(FROZEN_NOW)
def test_future_and_invalid_dates_redirect_to_today(client):
    for raw in ("2026-12-13", "2026-12-32", "not-a-date"):
        response = client.get(
            f"/today?date={raw}",
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/today"
