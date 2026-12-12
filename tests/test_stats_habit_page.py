"""Тесты страницы «Статистика привычки» (spec 8.8): шаблон stats/habit.html.

Проверяем статус-коды и наличие ключевых строк разметки, а не точные числа:
«сегодня» в тестах — date.today(), а роутер использует московскую таймзону,
поэтому отметки создаём за последние 3 дня. Точные формулы покрыты в
tests/test_stats.py.
"""
from __future__ import annotations

import re
from datetime import date, timedelta


def _mark_recent_days(make_completion, habit, statuses=("done", "done", "skipped")) -> None:
    """Отметки за последние 3 дня (k=0..2) — устойчиво к разнице таймзон."""
    today = date.today()
    for k, status in enumerate(statuses):
        make_completion(habit, today - timedelta(days=k), status)


class TestHabitStatsPageBasics:
    def test_active_habit_renders_200_and_key_strings(
        self, client, make_habit, make_completion
    ):
        habit = make_habit(name="Зарядка", created_days_ago=30)
        _mark_recent_days(make_completion, habit)

        resp = client.get(f"/stats/habits/{habit.id}")
        assert resp.status_code == 200
        html = resp.text
        # Шапка
        assert "Зарядка" in html
        assert "Редактировать" in html
        assert f'href="/habits/{habit.id}/edit' in html
        assert "Без категории" in html
        # KPI
        assert "Текущая серия" in html
        assert "Лучшая серия" in html
        assert "Процент за" in html
        assert "Всего выполнено" in html
        # График, таблица недель, пропуски
        assert 'id="habit-chart"' in html
        assert "По неделям" in html
        assert "Использовано" in html
        assert "в этом месяце" in html

    def test_numeric_habit_renders_200(self, client, make_habit, make_completion):
        habit = make_habit(
            name="Чтение",
            goal_type="numeric",
            target_value=30,
            unit="страниц",
            created_days_ago=30,
        )
        _mark_recent_days(make_completion, habit, statuses=("done", "partial", "done"))

        resp = client.get(f"/stats/habits/{habit.id}")
        assert resp.status_code == 200
        html = resp.text
        assert "Чтение" in html
        assert 'id="habit-chart"' in html

    def test_kpi_block_shows_streak_and_percent_markup(
        self, client, make_habit, make_completion
    ):
        habit = make_habit(name="Вода", created_days_ago=30)
        # done сегодня и вчера, skip позавчера — серия точно > 0 и процент есть.
        _mark_recent_days(make_completion, habit, statuses=("done", "done", "skipped"))

        html = client.get(f"/stats/habits/{habit.id}").text
        assert "подряд" in html  # подпись серии
        assert 'class="kpi kpi--fire"' in html
        assert "kpi-grid" in html
        # Процент-карточка: либо число с «%», либо «—» (пустая формула)
        assert re.search(r'kpi__value">\s*(\d+<small>%</small>|—)', html)
        # done/пропуска за период показываются раздельно
        assert "Пропущено:" in html

    def test_weeks_table_present(self, client, make_habit, make_completion):
        habit = make_habit(name="Медитация", created_days_ago=30)
        _mark_recent_days(make_completion, habit)

        html = client.get(f"/stats/habits/{habit.id}").text
        assert 'class="data-table data-table--cards"' in html
        assert "<thead>" in html
        assert "Неделя" in html
        assert 'data-label="Неделя"' in html
        assert 'data-label="Выполнено"' in html
        assert 'data-label="Процент"' in html
        assert "из" in html  # «done из expected»


class TestHabitStatsPageSwitches:
    def _assert_current(self, html: str, url_part: str) -> None:
        # Jinja экранирует «&» в href как «&amp;» — учитываем оба варианта.
        needle = url_part.replace("&", "&amp;")
        pattern = r'href="[^"]*' + re.escape(needle) + r'[^"]*"[^>]*aria-current="page"'
        assert re.search(pattern, html), f"нет активной ссылки на {url_part}"

    def test_period_15_and_30_render_with_active_link(
        self, client, make_habit, make_completion
    ):
        habit = make_habit(name="Прогулка", created_days_ago=30)
        _mark_recent_days(make_completion, habit)

        resp15 = client.get(f"/stats/habits/{habit.id}?period=15")
        assert resp15.status_code == 200
        self._assert_current(resp15.text, "period=15")

        resp30 = client.get(f"/stats/habits/{habit.id}?period=30")
        assert resp30.status_code == 200
        self._assert_current(resp30.text, "period=30")

        # По умолчанию активен 7-дневный период.
        default_html = client.get(f"/stats/habits/{habit.id}").text
        self._assert_current(default_html, "period=7&view=days")
        # На периоде 15 ссылка на 7 дней не подсвечена.
        assert not re.search(
            r'href="[^"]*period=7&amp;[^"]*"[^>]*aria-current="page"', resp15.text
        )

    def test_view_weeks_renders_200(self, client, make_habit, make_completion):
        habit = make_habit(name="Йога", created_days_ago=30)
        _mark_recent_days(make_completion, habit)

        resp = client.get(f"/stats/habits/{habit.id}?view=weeks")
        assert resp.status_code == 200
        html = resp.text
        self._assert_current(html, "view=weeks")
        assert "Выполнено по неделям" in html
        assert 'id="habit-chart"' in html

    def test_period_and_view_combined(self, client, make_habit, make_completion):
        habit = make_habit(name="Растяжка", created_days_ago=30)
        _mark_recent_days(make_completion, habit)

        resp = client.get(f"/stats/habits/{habit.id}?period=30&view=weeks")
        assert resp.status_code == 200
        self._assert_current(resp.text, "period=30&view=weeks")

    def test_unknown_period_and_view_fall_back_to_defaults(
        self, client, make_habit, make_completion
    ):
        habit = make_habit(name="Сон", created_days_ago=30)
        _mark_recent_days(make_completion, habit)

        resp = client.get(f"/stats/habits/{habit.id}?period=999&view=nope")
        assert resp.status_code == 200
        self._assert_current(resp.text, "period=7&view=days")


class TestHabitStatsPageEdgeCases:
    def test_404_for_missing_habit(self, client):
        resp = client.get("/stats/habits/99999")
        assert resp.status_code == 404

    def test_archived_habit_shows_badge(self, client, make_habit, make_completion):
        habit = make_habit(name="Старая привычка", is_archived=True, created_days_ago=30)
        _mark_recent_days(make_completion, habit)

        resp = client.get(f"/stats/habits/{habit.id}")
        assert resp.status_code == 200
        assert "В архиве" in resp.text

    def test_empty_habit_shows_empty_state(self, client, make_habit):
        habit = make_habit(name="Новая без отметок", created_days_ago=30)

        resp = client.get(f"/stats/habits/{habit.id}")
        assert resp.status_code == 200
        html = resp.text
        assert "Пока мало данных — отметьте несколько дней" in html
        # График и таблица недель скрыты в пустом состоянии.
        assert 'id="habit-chart"' not in html
        assert "По неделям" not in html
