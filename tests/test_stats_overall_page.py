"""Тесты страницы «Общая статистика» /stats (спека 8.9) и partial теплокарты."""
from __future__ import annotations

from datetime import timedelta

from app.config import local_today
from app.services.schedule import week_start


def _seed(session, make_category, make_habit, make_completion) -> dict:
    """Категория + две ежедневные привычки с отметками за последние три дня.

    Отметки (все done), по дням:
      today -> 2 (Зарядка + Вода), today-1 -> 2 (Зарядка + Вода),
      today-2 -> 1 (Зарядка); всего 5 отметок, серия Зарядки = 3.

    Возвращает данные для проверок (считаем день/неделю/месяц так же, как сервис).
    """
    today = local_today()
    category = make_category(name="Здоровье", icon="💧", color="#3B82F6")
    charging = make_habit(
        name="Зарядка",
        schedule_type="daily",
        created_on=today - timedelta(days=30),
        category_id=category.id,
        color="#6366F1",
        icon="🏃",
    )
    water = make_habit(
        name="Вода",
        schedule_type="daily",
        created_on=today - timedelta(days=30),
        category_id=category.id,
        color="#22C55E",
        icon="💧",
    )
    # Зарядка: сегодня, вчера, позавчера (серия 3).
    make_completion(charging, today, "done")
    make_completion(charging, today - timedelta(days=1), "done")
    make_completion(charging, today - timedelta(days=2), "done")
    # Вода: сегодня и вчера.
    make_completion(water, today, "done")
    make_completion(water, today - timedelta(days=1), "done")

    day_counts = {
        today: 2,                       # Зарядка + Вода
        today - timedelta(days=1): 2,   # Зарядка + Вода
        today - timedelta(days=2): 1,   # Зарядка
    }
    return {
        "today": today,
        "category": category,
        "charging": charging,
        "water": water,
        "day_counts": day_counts,
    }


class TestOverallStatsPage:
    def test_200_and_kpi_values(
        self, client, session, make_category, make_habit, make_completion
    ):
        data = _seed(session, make_category, make_habit, make_completion)
        resp = client.get("/stats")
        assert resp.status_code == 200
        html = resp.text

        assert "Всего выполнено" in html
        assert "Активных привычек" in html
        assert "Активных дней" in html
        assert "Общий процент" in html
        assert "Самая длинная серия" in html

        # 5 отметок done, 2 активные привычки, 3 активных дня.
        assert 'kpi__value">5</span>' in html
        assert 'kpi__value">2</span>' in html
        assert 'kpi__value">3</span>' in html
        # Общий процент: round(100 * 5 / 62) = 8 (31 день x 2 привычки).
        assert 'kpi__value">8<small>%</small>' in html
        # Самая длинная серия: 3 дня → «3<small>дня</small>».
        assert 'kpi__value">3<small>дня</small>' in html

    def test_top_habits_block(
        self, client, session, make_category, make_habit, make_completion
    ):
        data = _seed(session, make_category, make_habit, make_completion)
        resp = client.get("/stats")
        assert resp.status_code == 200
        html = resp.text

        assert "Самые успешные привычки" in html
        assert "Зарядка" in html
        assert "Вода" in html
        assert f'/stats/habits/{data["charging"].id}' in html
        assert f'/stats/habits/{data["water"].id}' in html
        # Проценты за 30 дней: Зарядка 3/30 → 10%, Вода 2/30 → 7%.
        assert '<td data-label="Процент за 30 дней">10%</td>' in html
        assert '<td data-label="Процент за 30 дней">7%</td>' in html
        # Серия лучшей привычки: chip--fire «🔥 3».
        assert 'chip chip--fire">🔥 3<' in html

    def test_best_day_week_month_displayed(
        self, client, session, make_category, make_habit, make_completion
    ):
        data = _seed(session, make_category, make_habit, make_completion)
        resp = client.get("/stats")
        assert resp.status_code == 200
        html = resp.text

        assert "Лучший день" in html
        assert "Лучшая неделя" in html
        assert "Лучший месяц" in html

        # Ожидаемые агрегаты считаем так же, как сервис: по датам отметок done.
        counts = data["day_counts"]
        best_day_count = max(counts.values())  # 2 отметки в каждый из двух дней
        assert f"{best_day_count} выполнено" in html

        by_week: dict = {}
        by_month: dict = {}
        for day, count in counts.items():
            ws = week_start(day)
            by_week[ws] = by_week.get(ws, 0) + count
            key = (day.year, day.month)
            by_month[key] = by_month.get(key, 0) + count
        assert f"{max(by_week.values())} выполнено" in html
        assert f"{max(by_month.values())} выполнено" in html

    def test_four_charts_heatmap_and_canvases(
        self, client, session, make_category, make_habit, make_completion
    ):
        _seed(session, make_category, make_habit, make_completion)
        resp = client.get("/stats")
        assert resp.status_code == 200
        html = resp.text

        assert "Активность за 12 недель" in html
        assert "По дням недели" in html
        assert "По категориям (30 дней)" in html
        assert "Теплокарта за 90 дней" in html

        # Три канваса Chart.js (теплокарта — не canvas).
        assert html.count("<canvas") == 3
        assert 'id="chart-activity"' in html
        assert 'id="chart-weekday"' in html
        assert 'id="chart-category"' in html

        # Теплокарта: сетка + не меньше 90 ячеек (включая заглушки выравнивания по Пн).
        assert "heatmap-grid" in html
        assert html.count('class="heatmap-cell') >= 90
        # Сегодняшний день (с отметками) подсвечен.
        assert "is-today" in html

    def test_heatmap_legend_present(
        self, client, session, make_category, make_habit, make_completion
    ):
        _seed(session, make_category, make_habit, make_completion)
        resp = client.get("/stats")
        assert resp.status_code == 200
        html = resp.text

        assert "heatmap-legend" in html
        assert html.count("heatmap-legend__cell") == 5
        assert "76–100%" in html

    def test_empty_state_on_clean_session(self, client, session):
        resp = client.get("/stats")
        assert resp.status_code == 200
        html = resp.text

        assert "Пока нет данных — отметьте первую привычку" in html
        # Графики и списки скрыты, KPI остаются с нулями.
        assert "<canvas" not in html
        assert "heatmap-grid" not in html
        assert "Самые успешные привычки" not in html
        assert "Всего выполнено" in html
