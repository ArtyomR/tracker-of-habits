"""Отметки через HTMX и fallback-формы (разделы 8.2, 9.2–9.3)."""
from __future__ import annotations

from datetime import date

import pytest
from freezegun import freeze_time
from sqlalchemy import select

from app.models import Completion

FROZEN_NOW = "2026-12-12 07:00:00"
TODAY = date(2026, 12, 12)
YESTERDAY = date(2026, 12, 11)

HX = {"HX-Request": "true"}


def _form(habit, day: date = TODAY, **extra) -> dict:
    data = {
        "habit_id": str(habit.id),
        "date": day.isoformat(),
        "view": "today",
        "next": f"/today?date={day.isoformat()}",
    }
    data.update(extra)
    return data


def _records(session, habit_id: int) -> list[Completion]:
    session.expire_all()
    return list(
        session.scalars(select(Completion).where(Completion.habit_id == habit_id)).all()
    )


@freeze_time(FROZEN_NOW)
def test_htmx_toggle_marks_done_and_returns_oob_blocks(client, session, make_habit):
    habit = make_habit("Медитация", created_on=date(2026, 11, 1))

    response = client.post(
        "/completions/toggle", data=_form(habit), headers=HX
    )

    assert response.status_code == 200
    html = response.text
    assert f'id="habit-row-{habit.id}"' in html
    assert "is-done" in html
    assert 'hx-swap-oob="outerHTML"' in html
    assert 'id="day-progress"' in html
    assert 'id="toasts"' in html
    assert "Выполнено 1 из 1" in html

    records = _records(session, habit.id)
    assert len(records) == 1
    assert records[0].status == "done"

    # Повторный клик снимает отметку.
    cleared = client.post("/completions/toggle", data=_form(habit), headers=HX)
    assert cleared.status_code == 200
    assert "is-done" not in cleared.text
    assert _records(session, habit.id) == []


@freeze_time(FROZEN_NOW)
def test_htmx_toggle_does_not_duplicate_record(client, session, make_habit):
    habit = make_habit("Зарядка", created_on=date(2026, 11, 1))

    client.post("/completions/toggle", data=_form(habit), headers=HX)
    client.post("/completions/toggle", data=_form(habit), headers=HX)
    client.post("/completions/toggle", data=_form(habit), headers=HX)

    records = _records(session, habit.id)
    assert len(records) == 1
    assert records[0].status == "done"


@freeze_time(FROZEN_NOW)
def test_normal_post_redirects_to_safe_next(client, make_habit):
    habit = make_habit("Чтение", created_on=date(2026, 11, 1))

    response = client.post(
        "/completions/toggle",
        data=_form(habit, next=f"/today?date={TODAY.isoformat()}"),
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == f"/today?date={TODAY.isoformat()}"


@freeze_time(FROZEN_NOW)
def test_normal_post_falls_back_to_view_url_and_rejects_external_next(
    client, make_habit
):
    habit = make_habit("Чтение", created_on=date(2026, 11, 1))

    response = client.post(
        "/completions/toggle",
        data=_form(habit, next="https://evil.example/"),
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"/today?date={TODAY.isoformat()}"

    calendar_response = client.post(
        "/completions/toggle",
        data=_form(habit, view="calendar", next="//evil.example/"),
        follow_redirects=False,
    )
    assert calendar_response.status_code == 303
    assert calendar_response.headers["location"] == f"/calendar?date={TODAY.isoformat()}"


@freeze_time(FROZEN_NOW)
def test_numeric_value_sets_done_and_partial(client, session, make_habit):
    habit = make_habit(
        "Вода",
        goal_type="numeric",
        target_value=9,
        unit="стаканов",
        created_on=date(2026, 11, 1),
    )

    partial = client.post(
        "/completions/value",
        data=_form(habit, value="6"),
        headers=HX,
    )
    assert partial.status_code == 200
    assert "Частично: 6 из 9 стаканов" in partial.text
    assert 'value="6"' in partial.text
    records = _records(session, habit.id)
    assert records[0].status == "partial"
    assert records[0].value == 6

    # Запятая как десятичный разделитель и полное выполнение.
    done = client.post(
        "/completions/value",
        data=_form(habit, value="9,5"),
        headers=HX,
    )
    assert done.status_code == 200
    assert "Выполнено" in done.text
    records = _records(session, habit.id)
    assert records[0].status == "done"
    assert records[0].value == 9.5


@freeze_time(FROZEN_NOW)
def test_numeric_zero_clears_completion(client, session, make_habit):
    habit = make_habit(
        "Вода",
        goal_type="numeric",
        target_value=9,
        unit="стаканов",
        created_on=date(2026, 11, 1),
    )
    client.post("/completions/value", data=_form(habit, value="5"), headers=HX)
    assert len(_records(session, habit.id)) == 1

    response = client.post(
        "/completions/value", data=_form(habit, value="0"), headers=HX
    )

    assert response.status_code == 200
    assert _records(session, habit.id) == []


@freeze_time(FROZEN_NOW)
def test_skip_uses_limit_then_reports_exhausted(
    client, session, make_habit
):
    habit = make_habit(
        "Без сахара",
        monthly_skip_limit=1,
        created_on=date(2026, 11, 1),
    )

    first = client.post("/completions/skip", data=_form(habit), headers=HX)
    assert first.status_code == 200
    assert "Пропуск" in first.text
    assert "Осталось 0 пропусков" in first.text
    records = _records(session, habit.id)
    assert len(records) == 1
    assert records[0].status == "skipped"

    # Лимит исчерпан: вторая отметка не создаётся, HTMX получает ошибку.
    second = client.post(
        "/completions/skip", data=_form(habit, day=YESTERDAY), headers=HX
    )
    assert second.status_code == 200
    assert "Лимит пропусков исчерпан" in second.text
    assert 'toast--error' in second.text
    assert len(_records(session, habit.id)) == 1


@freeze_time(FROZEN_NOW)
def test_skip_limit_error_normal_post_adds_preset_toast(client, make_habit):
    habit = make_habit(
        "Без сахара",
        monthly_skip_limit=0,
        created_on=date(2026, 11, 1),
    )

    response = client.post(
        "/completions/skip", data=_form(habit), follow_redirects=False
    )

    assert response.status_code == 303
    assert "toast=skip-limit" in response.headers["location"]


@freeze_time(FROZEN_NOW)
def test_skip_can_be_removed(client, session, make_habit):
    habit = make_habit(
        "Без сахара",
        monthly_skip_limit=2,
        created_on=date(2026, 11, 1),
    )
    client.post("/completions/skip", data=_form(habit), headers=HX)

    response = client.post("/completions/skip", data=_form(habit), headers=HX)

    assert response.status_code == 200
    assert _records(session, habit.id) == []
    # Форма снова предлагает поставить пропуск.
    assert "Пропустить" in response.text


@freeze_time(FROZEN_NOW)
def test_missing_or_archived_habit_returns_404(client, make_habit):
    archived = make_habit("Старая", is_archived=True, created_on=date(2026, 11, 1))

    missing = client.post(
        "/completions/toggle",
        data={"habit_id": "9999", "date": TODAY.isoformat()},
        headers=HX,
    )
    assert missing.status_code == 404

    archived_response = client.post(
        "/completions/toggle", data=_form(archived), headers=HX
    )
    assert archived_response.status_code == 404


@freeze_time(FROZEN_NOW)
def test_future_date_is_not_written(client, session, make_habit):
    habit = make_habit("Чтение", created_on=date(2026, 11, 1))

    response = client.post(
        "/completions/toggle",
        data=_form(habit, day=date(2026, 12, 13)),
        headers=HX,
    )

    assert response.status_code == 200
    assert "Нельзя отмечать будущие дни" in response.text
    assert _records(session, habit.id) == []


@freeze_time(FROZEN_NOW)
def test_date_before_creation_is_not_written(client, session, make_habit):
    habit = make_habit("Новая", created_on=TODAY)

    response = client.post(
        "/completions/toggle", data=_form(habit, day=YESTERDAY), headers=HX
    )

    assert response.status_code == 200
    assert "Дата раньше создания привычки" in response.text
    assert _records(session, habit.id) == []


@freeze_time(FROZEN_NOW)
def test_invalid_date_returns_400(client, make_habit):
    habit = make_habit("Чтение", created_on=date(2026, 11, 1))

    response = client.post(
        "/completions/toggle", data=_form(habit, date="not-a-date"), headers=HX
    )

    assert response.status_code == 400


@freeze_time(FROZEN_NOW)
def test_calendar_view_returns_oob_day_panel(client, make_habit):
    habit = make_habit("Чтение", created_on=date(2026, 11, 1))

    response = client.post(
        "/completions/toggle",
        data=_form(habit, view="calendar", next=f"/calendar?date={TODAY.isoformat()}"),
        headers=HX,
    )

    assert response.status_code == 200
    html = response.text
    assert 'id="calendar-panel"' in html
    assert 'hx-swap-oob="innerHTML"' in html
    assert "Выполнено 1 из 1" in html


@freeze_time(FROZEN_NOW)
def test_value_form_renders_target_caption(client, make_habit):
    habit = make_habit(
        "Вода",
        goal_type="numeric",
        target_value=9,
        unit="стаканов",
        created_on=date(2026, 11, 1),
    )

    page = client.get("/today").text

    assert f'id="habit-row-{habit.id}"' in page
    assert "из 9 стаканов" in page
    assert 'name="value"' in page
    assert 'hx-post="/completions/value"' in page


@pytest.mark.parametrize("next_url", ["/today", "/calendar", "/habits"])
@freeze_time(FROZEN_NOW)
def test_normal_post_accepts_local_next_paths(client, make_habit, next_url):
    habit = make_habit("Чтение", created_on=date(2026, 11, 1))

    response = client.post(
        "/completions/toggle",
        data=_form(habit, next=next_url),
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == next_url
