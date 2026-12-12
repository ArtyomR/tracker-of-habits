"""Страница календаря: сетка, сводка, панель дня и HTMX-фрагмент (раздел 8.7)."""
from __future__ import annotations

from datetime import date

from freezegun import freeze_time

FROZEN_NOW = "2026-12-12 10:00:00"


def _seed_basic(session, make_habit, make_completion):
    """Ежедневная привычка с 5 выполнениями и 1 пропуском в декабре 2026."""
    habit = make_habit("Чтение", created_on=date(2026, 11, 1))
    for day in range(1, 6):
        make_completion(habit, date(2026, 12, day), "done")
    make_completion(habit, date(2026, 12, 6), "skipped")
    return habit


@freeze_time(FROZEN_NOW)
def test_calendar_page_renders_grid_summary_and_legend(
    client, session, make_habit, make_completion
):
    _seed_basic(session, make_habit, make_completion)

    response = client.get("/calendar")

    assert response.status_code == 200
    html = response.text
    assert "Календарь" in html
    assert "Декабрь 2026" in html
    for weekday in ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"):
        assert weekday in html

    # Каждая ячейка сетки начинается с class="calendar-cell <уровень>".
    cell_count = html.count('class="calendar-cell ')
    assert cell_count >= 31
    assert cell_count % 7 == 0

    # Сводка месяца: 5 done, 12 expected, 1 skip → round(100*5/(12-1)) = 45%.
    assert "Выполнено 5 из 12" in html
    assert "45<small>%</small>" in html
    assert "пропусков использовано" in html

    # Легенда теплокарты.
    for label in ("0", "1–33%", "34–66%", "67–99%", "100%"):
        assert label in html


@freeze_time(FROZEN_NOW)
def test_invalid_month_falls_back_to_current_month(client):
    for raw in ("2026-13", "abc", "2026-1"):
        response = client.get(f"/calendar?month={raw}")
        assert response.status_code == 200
        assert "Декабрь 2026" in response.text


@freeze_time(FROZEN_NOW)
def test_previous_month_label(client):
    response = client.get("/calendar?month=2026-11")
    assert response.status_code == 200
    assert "Ноябрь 2026" in response.text


@freeze_time(FROZEN_NOW)
def test_selected_date_highlights_cell_and_fills_panel(
    client, session, make_habit, make_completion
):
    reading = make_habit(
        "Чтение",
        goal_type="numeric",
        target_value=30,
        unit="страниц",
        created_on=date(2026, 11, 1),
    )
    water = make_habit(
        "Вода",
        goal_type="numeric",
        target_value=9,
        unit="стаканов",
        created_on=date(2026, 11, 1),
    )
    make_completion(reading, date(2026, 12, 10), "done", value=30)
    make_completion(water, date(2026, 12, 10), "partial", value=6)

    response = client.get("/calendar?date=2026-12-10")

    assert response.status_code == 200
    html = response.text
    assert "is-selected" in html
    assert "10 декабря" in html
    assert "Чтение" in html
    assert "Вода" in html
    assert "Выполнено 1 из 2" in html
    assert "Частично: 6 из 9 стаканов" in html
    # Панель даёт править прошлое обычными формами.
    assert 'action="/completions/value"' in html
    assert 'action="/completions/skip"' in html
    assert 'name="next"' in html


@freeze_time(FROZEN_NOW)
def test_day_fragment_returns_panel_without_page_shell(
    client, session, make_habit, make_completion
):
    habit = make_habit("Медитация", created_on=date(2026, 11, 1))
    make_completion(habit, date(2026, 12, 10), "done")

    response = client.get(
        "/calendar/day?date=2026-12-10&month=2026-12",
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    fragment = response.text
    assert "<html" not in fragment.lower()
    assert "<!doctype" not in fragment.lower()
    assert 'id="calendar-panel"' not in fragment
    assert "10 декабря" in fragment
    assert "Выполнено 1 из 1" in fragment


def test_day_redirects_without_htmx(client):
    response = client.get(
        "/calendar/day?date=2026-12-10&month=2026-12",
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/calendar?month=2026-12&date=2026-12-10"


@freeze_time(FROZEN_NOW)
def test_future_day_is_not_editable(client, session, make_habit):
    make_habit(
        "Вода",
        goal_type="numeric",
        target_value=9,
        unit="стаканов",
        created_on=date(2026, 11, 1),
    )

    response = client.get("/calendar?date=2026-12-20")

    assert response.status_code == 200
    html = response.text
    assert "is-future" in html
    assert "Будущий день" in html
    assert 'action="/completions/value"' not in html
    assert 'action="/completions/toggle"' not in html
    assert 'action="/completions/skip"' not in html


@freeze_time(FROZEN_NOW)
def test_empty_month_shows_empty_state(client):
    response = client.get("/calendar?month=2026-11")

    assert response.status_code == 200
    assert "Ноябрь 2026" in response.text
    assert "Пока нет данных за этот месяц" in response.text
