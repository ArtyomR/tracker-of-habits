"""Список привычек и форма создания/редактирования (разделы 8.3–8.4)."""
from __future__ import annotations

from datetime import date, time

import pytest
from freezegun import freeze_time
from sqlalchemy import func, select

from app.models import Completion, Habit
from app.schemas import HABIT_COLORS, HABIT_ICONS

FROZEN_NOW = "2026-12-12 10:00:00"  # суббота, неделя Пн 7 — Вс 13 декабря


def _habit_count(session) -> int:
    return int(session.scalar(select(func.count(Habit.id))) or 0)


def _completion_count(session) -> int:
    return int(session.scalar(select(func.count(Completion.id))) or 0)


# ---------------------------------------------------------------------------
# 8.3 Список привычек
# ---------------------------------------------------------------------------


class TestHabitsList:
    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_active_cards_show_streak_week_progress_and_skips(
        self, client, session, make_habit, make_completion, make_category
    ):
        category = make_category(name="Здоровье", icon="❤️", color="#10B981")
        habit = make_habit(
            "Вода",
            category_id=category.id,
            icon="💧",
            color="#0EA5E9",
            created_on=date(2026, 12, 7),
            monthly_skip_limit=2,
        )
        make_completion(habit, date(2026, 12, 7), "done")
        make_completion(habit, date(2026, 12, 8), "done")
        make_completion(habit, date(2026, 12, 9), "done")
        make_completion(habit, date(2026, 12, 10), "skipped")
        # 11 декабря выполнено, 12-е (сегодня) ещё не отмечено: серия = 4.
        make_completion(habit, date(2026, 12, 11), "done")
        make_habit("Старая привычка", is_archived=True, created_on=date(2026, 11, 1))

        response = client.get("/habits")

        assert response.status_code == 200
        html = response.text
        assert "Привычки" in html
        assert "Новая привычка" in html
        assert "Вода" in html
        assert "Здоровье" in html
        assert "Старая привычка" not in html
        # 4 выполнено из 6 запланированных дней (Пн–Сб), 67%.
        assert "4/6 дней на этой неделе" in html
        assert "67%" in html
        assert "4 дня подряд" in html
        # Один пропуск из двух израсходован.
        assert "Осталось 1 пропуск в этом месяце" in html
        assert f'data-habit-id="{habit.id}"' in html
        assert 'data-menu-toggle' in html
        assert "Редактировать" in html
        assert "В архив" in html
        assert "Удалить" in html
        assert "Отметки тоже удалятся. Действие необратимо" in html

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_archived_filter_shows_dimmed_cards_with_restore(
        self, client, make_habit
    ):
        active = make_habit("Активная")
        archived = make_habit("Архивная", is_archived=True)

        response = client.get("/habits?status=archived")

        assert response.status_code == 200
        html = response.text
        assert "Архивная" in html
        assert "Активная" not in html
        assert "is-archived" in html
        assert "В архиве" in html
        assert f'action="/habits/{archived.id}/unarchive"' in html
        assert f'action="/habits/{archived.id}/archive"' not in html
        assert f'action="/habits/{archived.id}/delete"' in html
        assert f'data-habit-id="{active.id}"' not in html

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_all_filter_sorts_active_then_archived(self, client, make_habit):
        make_habit("Гамма", created_on=date(2026, 11, 1))
        make_habit("Альфа", created_on=date(2026, 11, 1))
        make_habit("Бета", created_on=date(2026, 12, 5))
        make_habit("Архив-Я", is_archived=True, created_on=date(2026, 12, 10))
        make_habit("Архив-А", is_archived=True, created_on=date(2026, 11, 1))

        html = client.get("/habits?status=all").text

        assert html.index("Бета") < html.index("Альфа") < html.index("Гамма")
        # Внутри архива — по названию, и архив всегда ниже активных.
        assert html.index("Гамма") < html.index("Архив-А") < html.index("Архив-Я")

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_status_defaults_to_active_and_unknown_falls_back(self, client, make_habit):
        make_habit("Активная")
        make_habit("Архивная", is_archived=True)

        for url in ("/habits", "/habits?status=unknown"):
            html = client.get(url).text
            assert "Активная" in html
            assert "Архивная" not in html
            assert 'aria-current="page">Активные' in html

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_category_filter_and_empty_category_state(
        self, client, make_habit, make_category
    ):
        health = make_category(name="Здоровье")
        study = make_category(name="Учёба")
        make_habit("Вода", category_id=health.id)
        make_habit("Чтение", category_id=study.id)

        health_html = client.get(f"/habits?category={health.id}").text
        assert "Вода" in health_html
        assert "Чтение" not in health_html
        assert f'value="{health.id}" selected' in health_html

        empty_html = client.get(
            "/habits?status=archived&category=" + str(health.id)
        ).text
        assert "В архиве пока пусто" in empty_html

    def test_empty_states_for_active_and_archive(self, client):
        active_html = client.get("/habits").text
        assert "Пока нет привычек" in active_html
        assert "Добавьте первую — и начнём." in active_html

        archive_html = client.get("/habits?status=archived").text
        assert "В архиве пока пусто" in archive_html

    def test_category_without_habits_has_dedicated_empty_state(
        self, client, make_category
    ):
        category = make_category(name="Спорт")

        html = client.get(f"/habits?category={category.id}").text

        assert "В этой категории пока нет привычек" in html
        assert f'href="/habits?status=active"' in html

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_times_per_week_card_uses_weekly_target_and_skip_chip(
        self, client, make_habit, make_completion
    ):
        habit = make_habit(
            "Бассейн",
            schedule_type="times_per_week",
            times_per_week=3,
            monthly_skip_limit=1,
            created_on=date(2026, 12, 7),
        )
        make_completion(habit, date(2026, 12, 7), "done")
        make_completion(habit, date(2026, 12, 8), "done")
        make_completion(habit, date(2026, 12, 9), "skipped")

        html = client.get("/habits").text

        assert "2/3 на этой неделе" in html
        assert "67%" in html
        # Выполнение + пропуск закрыли недельную цель (3 из 3).
        assert "1 неделя подряд" in html
        assert "Осталось 0 пропусков в этом месяце" in html
        assert "chip--danger" in html

    def test_toast_query_shows_message_and_unknown_is_ignored(self, client):
        archived = client.get("/habits?toast=archived").text
        assert "Привычка в архиве" in archived
        assert "toast--info" in archived

        unknown = client.get("/habits?toast=whatever").text
        assert "Привычка в архиве" not in unknown
        assert "toast toast--" not in unknown

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_actions_preserve_current_url_as_next(self, client, make_habit, make_category):
        category = make_category(name="Дом")
        habit = make_habit("Уборка", category_id=category.id)

        html = client.get(f"/habits?status=all&category={category.id}").text

        assert f'action="/habits/{habit.id}/archive"' in html
        assert f'action="/habits/{habit.id}/delete"' in html
        assert (
            f'value="/habits?status=all&amp;category={category.id}"' in html
        )
        assert f"/habits/{habit.id}/edit?next=" in html
        assert 'name="status" value="all"' in html


# ---------------------------------------------------------------------------
# 8.4 Форма создания и редактирования
# ---------------------------------------------------------------------------


class TestHabitFormPages:
    def test_new_form_renders_all_fields(self, client, make_category):
        make_category(name="Здоровье")
        html = client.get("/habits/new").text

        assert "Новая привычка" in html
        assert 'action="/habits"' in html
        assert "data-dirty-guard" in html
        for field in (
            "name",
            "category_id",
            "icon",
            "color",
            "schedule_type",
            "weekdays",
            "times_per_week",
            "goal_type",
            "target_value",
            "unit",
            "reminder_enabled",
            "reminder_time",
            "monthly_skip_limit",
        ):
            assert f'name="{field}"' in html
        # Иконки и цвета — из общих палитр.
        assert html.count('name="icon"') == len(HABIT_ICONS)
        assert html.count('name="color"') == len(HABIT_COLORS)
        assert html.count('name="weekdays"') == 7
        for value in range(1, 8):
            assert f'name="weekdays" value="{value}"' in html
        for value in ("daily", "weekdays", "times_per_week"):
            assert f'name="schedule_type" value="{value}"' in html
        for value in ("binary", "numeric"):
            assert f'name="goal_type" value="{value}"' in html
        assert 'name="monthly_skip_limit"' in html
        assert 'value="2"' in html
        assert "В демо уведомления не отправляются" in html
        assert "Предпросмотр" in html
        assert 'class="preview-card"' in html
        assert "Без категории" in html
        # Живой предпросмотр инициализируется Alpine вызовом фабрики данных.
        assert 'x-data="habitForm()"' in html
        assert "scheduleLabel()" in html

    def test_edit_form_prefills_all_fields(
        self, client, session, make_category, make_habit
    ):
        category = make_category(name="Здоровье")
        habit = make_habit(
            "Чтение",
            category_id=category.id,
            icon="📚",
            color="#0EA5E9",
            schedule_type="weekdays",
            weekdays="1,3,5",
            goal_type="numeric",
            target_value=30.5,
            unit="страниц",
            monthly_skip_limit=4,
        )
        habit.reminder_time = time(8, 30)
        session.add(habit)
        session.commit()

        html = client.get(
            f"/habits/{habit.id}/edit?next=%2Fhabits%3Fstatus%3Darchived"
        ).text

        assert "Редактировать привычку" in html
        assert f'action="/habits/{habit.id}"' in html
        assert 'value="Чтение"' in html
        assert f'value="{habit.icon}"' in html
        assert f'value="{habit.color}"' in html
        assert 'name="category_id"' in html
        assert f'value="{category.id}" selected' in html
        assert 'name="schedule_type" value="weekdays" checked' in html
        for day in ("1", "3", "5"):
            assert f'name="weekdays" value="{day}" checked' in html
        for day in ("2", "4", "6", "7"):
            assert f'name="weekdays" value="{day}" checked' not in html
        assert 'name="goal_type" value="numeric" checked' in html
        assert 'value="30.5"' in html
        assert 'value="страниц"' in html
        assert 'name="reminder_enabled" value="1" checked' in html
        assert 'value="08:30"' in html
        assert 'name="monthly_skip_limit"' in html
        assert 'value="4"' in html
        assert 'name="next" value="/habits?status=archived"' in html
        assert 'href="/habits?status=archived"' in html
        assert "Сохранить" in html
        assert "Отмена" in html

    def test_new_form_limits_next_to_local_paths(self, client):
        assert 'name="next" value="/calendar"' in client.get(
            "/habits/new?next=/calendar"
        ).text
        for unsafe in ("https://evil.example/x", "//evil.example/x"):
            html = client.get("/habits/new", params={"next": unsafe}).text
            assert 'name="next" value="/habits"' in html
            assert "evil.example" not in html

    def test_edit_page_duplicate_name_warning_case_insensitive(
        self, client, make_habit
    ):
        make_habit("Вода")
        duplicate = make_habit("вода")

        html = client.get(f"/habits/{duplicate.id}/edit").text

        assert "Похоже, такая привычка уже есть." in html

    def test_edit_missing_habit_returns_404(self, client):
        assert client.get("/habits/99999/edit").status_code == 404


# ---------------------------------------------------------------------------
# Создание привычки
# ---------------------------------------------------------------------------


class TestCreateHabit:
    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_daily_create_normalizes_values_and_redirects_to_today(
        self, client, session, make_category
    ):
        category = make_category(name="Учёба")

        response = client.post(
            "/habits",
            data={
                "name": "  Чтение   книг  ",
                "category_id": str(category.id),
                "icon": "📚",
                "color": "#0ea5e9",
                "schedule_type": "daily",
                "goal_type": "numeric",
                "target_value": "30,5",
                "unit": "  страниц  ",
                "reminder_enabled": "1",
                "reminder_time": "08:30",
                "monthly_skip_limit": "4",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/today?toast=created"

        session.expire_all()
        habit = session.scalar(select(Habit))
        assert habit is not None
        assert habit.name == "Чтение книг"
        assert habit.category_id == category.id
        assert habit.icon == "📚"
        assert habit.color == "#0EA5E9"
        assert habit.schedule_type == "daily"
        assert habit.weekdays is None
        assert habit.times_per_week is None
        assert habit.goal_type == "numeric"
        assert habit.target_value == pytest.approx(30.5)
        assert habit.unit == "страниц"
        assert habit.reminder_time == time(8, 30)
        assert habit.monthly_skip_limit == 4
        assert habit.is_archived is False
        assert habit.created_at is not None

        followed = client.get(response.headers["location"]).text
        assert "Привычка создана" in followed

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_weekdays_create_not_scheduled_today_redirects_to_habits(
        self, client, session
    ):
        response = client.post(
            "/habits",
            data={
                "name": "Бассейн",
                "icon": "🏊",
                "color": "#0EA5E9",
                "schedule_type": "weekdays",
                "weekdays": ["1", "3", "5", "5"],
                "goal_type": "binary",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/habits?toast=created"

        session.expire_all()
        habit = session.scalar(select(Habit))
        assert habit is not None
        assert habit.weekdays == "1,3,5"
        assert habit.times_per_week is None

        followed = client.get(response.headers["location"]).text
        assert "Привычка создана" in followed
        assert "Пн, Ср, Пт" in followed

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_weekdays_create_scheduled_today_redirects_to_today(self, client, session):
        response = client.post(
            "/habits",
            data={
                "name": "Субботняя уборка",
                "schedule_type": "weekdays",
                "weekdays": ["6", "7"],
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/today?toast=created"
        session.expire_all()
        assert session.scalar(select(Habit)).weekdays == "6,7"

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_times_per_week_create_redirects_to_today(self, client, session):
        response = client.post(
            "/habits",
            data={
                "name": "Спортзал",
                "schedule_type": "times_per_week",
                "times_per_week": "5",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/today?toast=created"
        session.expire_all()
        habit = session.scalar(select(Habit))
        assert habit.times_per_week == 5
        assert habit.weekdays is None

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_binary_create_ignores_target_and_unit(self, client, session):
        response = client.post(
            "/habits",
            data={
                "name": "Медитация",
                "goal_type": "binary",
                "target_value": "30",
                "unit": "минут",
                "schedule_type": "daily",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        session.expire_all()
        habit = session.scalar(select(Habit))
        assert habit.goal_type == "binary"
        assert habit.target_value is None
        assert habit.unit is None

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_minimal_create_applies_defaults(self, client, session):
        response = client.post(
            "/habits", data={"name": "Дыхание"}, follow_redirects=False
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/today?toast=created"
        session.expire_all()
        habit = session.scalar(select(Habit))
        assert habit.category_id is None
        assert habit.icon == HABIT_ICONS[0]
        assert habit.color == HABIT_COLORS[0]
        assert habit.schedule_type == "daily"
        assert habit.goal_type == "binary"
        assert habit.monthly_skip_limit == 2
        assert habit.reminder_time is None

    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            ({"name": ""}, "Введите название от 1 до 80 символов"),
            ({"name": "   "}, "Введите название от 1 до 80 символов"),
            ({"name": "x" * 81}, "Введите название от 1 до 80 символов"),
            (
                {"name": "Тест", "goal_type": "numeric", "target_value": "0", "unit": "раз"},
                "Цель должна быть больше 0",
            ),
            (
                {"name": "Тест", "goal_type": "numeric", "target_value": "", "unit": "раз"},
                "Цель должна быть больше 0",
            ),
            (
                {"name": "Тест", "goal_type": "numeric", "target_value": "5", "unit": ""},
                "Укажите единицу измерения (1–20 символов)",
            ),
            (
                {"name": "Тест", "goal_type": "numeric", "target_value": "5", "unit": "a" * 21},
                "Укажите единицу измерения (1–20 символов)",
            ),
            (
                {"name": "Тест", "schedule_type": "weekdays"},
                "Выберите хотя бы один день недели",
            ),
            (
                {"name": "Тест", "schedule_type": "times_per_week", "times_per_week": "0"},
                "Количество раз в неделю — от 1 до 7",
            ),
            (
                {"name": "Тест", "schedule_type": "times_per_week", "times_per_week": "8"},
                "Количество раз в неделю — от 1 до 7",
            ),
            (
                {"name": "Тест", "monthly_skip_limit": "32"},
                "Лимит пропусков — от 0 до 31",
            ),
            (
                {"name": "Тест", "reminder_enabled": "1", "reminder_time": "25:00"},
                "Время в формате ЧЧ:ММ",
            ),
            ({"name": "Тест", "color": "not-a-color"}, "Выберите цвет"),
            (
                {"name": "Тест", "category_id": "9999"},
                "Выберите категорию из списка",
            ),
            (
                {"name": "Тест", "category_id": "abc"},
                "Выберите категорию из списка",
            ),
        ],
    )
    def test_invalid_create_returns_422_without_saving(
        self, client, session, payload, message
    ):
        data = {"icon": "✅", "color": "#6366F1", **payload}
        before = _habit_count(session)

        response = client.post("/habits", data=data, follow_redirects=False)

        assert response.status_code == 422
        assert message in response.text
        assert "Проверьте поля формы." in response.text
        assert 'aria-invalid="true"' in response.text
        assert _habit_count(session) == before

    def test_invalid_create_keeps_entered_values(self, client):
        response = client.post(
            "/habits",
            data={
                "name": "  Моя привычка ",
                "icon": "🏃",
                "color": "#F59E0B",
                "schedule_type": "times_per_week",
                "times_per_week": "9",
            },
            follow_redirects=False,
        )

        assert response.status_code == 422
        assert 'value="  Моя привычка "' in response.text
        assert 'name="icon" value="🏃" checked' in response.text
        assert 'value="#F59E0B" checked' in response.text
        assert 'name="times_per_week"' in response.text
        assert 'value="9"' in response.text

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_duplicate_name_is_allowed_but_warned(self, client, session, make_habit):
        make_habit("Вода")

        duplicate = client.post(
            "/habits", data={"name": "ВОДА"}, follow_redirects=False
        )
        assert duplicate.status_code == 303
        session.expire_all()
        assert _habit_count(session) == 2

        warned = client.post(
            "/habits",
            data={
                "name": "вода",
                "goal_type": "numeric",
                "target_value": "",
                "unit": "раз",
            },
            follow_redirects=False,
        )
        assert warned.status_code == 422
        assert "Похоже, такая привычка уже есть." in warned.text
        assert _habit_count(session) == 2


# ---------------------------------------------------------------------------
# Редактирование привычки
# ---------------------------------------------------------------------------


class TestUpdateHabit:
    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_update_changes_fields_and_preserves_history(
        self, client, session, make_habit, make_completion, make_category
    ):
        category = make_category(name="Учёба")
        habit = make_habit(
            "Старое имя",
            created_on=date(2026, 11, 1),
            goal_type="binary",
        )
        original_created_at = habit.created_at
        make_completion(habit, date(2026, 11, 30), "done")
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "skipped")

        response = client.post(
            f"/habits/{habit.id}",
            data={
                "name": "Новое имя",
                "category_id": str(category.id),
                "icon": "📚",
                "color": "#0ea5e9",
                "schedule_type": "weekdays",
                "weekdays": ["2", "4"],
                "goal_type": "numeric",
                "target_value": "10",
                "unit": "минут",
                "reminder_enabled": "1",
                "reminder_time": "07:15",
                "monthly_skip_limit": "3",
                "next": "/habits?status=active",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/habits?status=active&toast=saved"

        session.expire_all()
        updated = session.get(Habit, habit.id)
        assert updated is not None
        assert updated.name == "Новое имя"
        assert updated.category_id == category.id
        assert updated.icon == "📚"
        assert updated.color == "#0EA5E9"
        assert updated.schedule_type == "weekdays"
        assert updated.weekdays == "2,4"
        assert updated.times_per_week is None
        assert updated.goal_type == "numeric"
        assert updated.target_value == pytest.approx(10)
        assert updated.unit == "минут"
        assert updated.reminder_time == time(7, 15)
        assert updated.monthly_skip_limit == 3
        assert updated.created_at == original_created_at
        assert _completion_count(session) == 3

        followed = client.get(response.headers["location"]).text
        assert "Изменения сохранены" in followed

    def test_update_clears_fields_for_new_schedule_and_goal(
        self, client, session, make_habit
    ):
        habit = make_habit(
            "Плавание",
            schedule_type="times_per_week",
            times_per_week=4,
            goal_type="numeric",
            target_value=5,
            unit="раз",
        )
        habit.reminder_time = time(9, 0)
        session.add(habit)
        session.commit()

        response = client.post(
            f"/habits/{habit.id}",
            data={
                "name": "Плавание",
                "schedule_type": "daily",
                "goal_type": "binary",
                "next": "/habits",
            },
            follow_redirects=False,
        )

        assert response.status_code == 303
        session.expire_all()
        updated = session.get(Habit, habit.id)
        assert updated.schedule_type == "daily"
        assert updated.times_per_week is None
        assert updated.weekdays is None
        assert updated.goal_type == "binary"
        assert updated.target_value is None
        assert updated.unit is None
        assert updated.reminder_time is None

    def test_update_invalid_returns_422_and_keeps_values(self, client, session, make_habit):
        habit = make_habit("Вода", goal_type="binary")
        before_name = habit.name

        response = client.post(
            f"/habits/{habit.id}",
            data={
                "name": "Вода",
                "goal_type": "numeric",
                "target_value": "",
                "unit": "раз",
                "next": "/habits",
            },
            follow_redirects=False,
        )

        assert response.status_code == 422
        assert "Цель должна быть больше 0" in response.text
        session.expire_all()
        assert session.get(Habit, habit.id).name == before_name
        assert session.get(Habit, habit.id).goal_type == "binary"

    def test_update_replaces_previous_toast_in_next_url(self, client, make_habit):
        habit = make_habit("Вода")

        response = client.post(
            f"/habits/{habit.id}",
            data={"name": "Вода", "next": "/habits?status=active&toast=archived"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/habits?status=active&toast=saved"

    @pytest.mark.parametrize("unsafe_next", ["https://evil.example/x", "//evil.example/x", ""])
    def test_update_unsafe_next_falls_back_to_habits(self, client, make_habit, unsafe_next):
        habit = make_habit("Вода")

        response = client.post(
            f"/habits/{habit.id}",
            data={"name": "Вода", "next": unsafe_next},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/habits?toast=saved"

    def test_update_missing_habit_returns_404(self, client):
        response = client.post(
            "/habits/99999",
            data={"name": "Нет"},
            follow_redirects=False,
        )
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Архив и удаление
# ---------------------------------------------------------------------------


class TestArchiveAndDelete:
    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_archive_marks_habit_and_hides_from_active_list(self, client, session, make_habit):
        habit = make_habit("Вода", created_on=date(2026, 12, 1))
        assert "Вода" in client.get("/habits").text

        response = client.post(
            f"/habits/{habit.id}/archive",
            data={"next": "/habits"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/habits?toast=archived"

        session.expire_all()
        archived = session.get(Habit, habit.id)
        assert archived.is_archived is True
        assert archived.archived_at is not None

        assert "Вода" not in client.get("/habits").text
        archived_html = client.get("/habits?status=archived").text
        assert "Вода" in archived_html
        assert "В архиве" in archived_html

        followed = client.get(response.headers["location"]).text
        assert "Привычка в архиве" in followed

    def test_unarchive_restores_habit(self, client, session, make_habit):
        habit = make_habit("Вода", is_archived=True)
        habit.archived_at = habit.created_at
        session.add(habit)
        session.commit()

        response = client.post(
            f"/habits/{habit.id}/unarchive",
            data={"next": "/habits?status=archived"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/habits?status=archived&toast=restored"

        session.expire_all()
        restored = session.get(Habit, habit.id)
        assert restored.is_archived is False
        assert restored.archived_at is None
        assert "Вода" in client.get("/habits").text

        followed = client.get(response.headers["location"]).text
        assert "Привычка возвращена" in followed

    @freeze_time(FROZEN_NOW, tz_offset=3)
    def test_delete_cascades_completions(self, client, session, make_habit, make_completion):
        habit = make_habit("Вода", created_on=date(2026, 12, 1))
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "skipped")
        assert _completion_count(session) == 2

        response = client.post(
            f"/habits/{habit.id}/delete",
            data={"next": "/habits"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert response.headers["location"] == "/habits?toast=deleted"

        session.expire_all()
        assert session.get(Habit, habit.id) is None
        assert _completion_count(session) == 0
        assert "Вода" not in client.get("/habits").text

        followed = client.get(response.headers["location"]).text
        assert "Привычка удалена" in followed

    @pytest.mark.parametrize(
        "suffix",
        ["/archive", "/unarchive", "/delete"],
    )
    def test_missing_habit_actions_return_404(self, client, suffix):
        response = client.post(
            f"/habits/99999{suffix}", data={"next": "/habits"}, follow_redirects=False
        )
        assert response.status_code == 404

    def test_archive_and_delete_fall_back_for_unsafe_next(self, client, make_habit):
        archived = make_habit("Вода")
        response = client.post(
            f"/habits/{archived.id}/archive",
            data={"next": "https://evil.example/x"},
            follow_redirects=False,
        )
        assert response.headers["location"] == "/habits?toast=archived"

        deleted = make_habit("Чай")
        response = client.post(
            f"/habits/{deleted.id}/delete",
            data={"next": "//evil.example/x"},
            follow_redirects=False,
        )
        assert response.headers["location"] == "/habits?toast=deleted"
