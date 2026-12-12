from __future__ import annotations

from datetime import date, datetime

from freezegun import freeze_time

from app.services import stats


class TestPeriodStat:
    def test_percent_7_15_30_with_skips(self, session, make_habit, make_completion):
        # Daily habit, 15-day window ending 2026-12-12.
        habit = make_habit(schedule_type="daily", created_on=date(2026, 11, 20))
        # Mark 10 days as done, 2 as skipped in last 15 days, rest missing.
        # Range 2026-11-28 .. 2026-12-12 (15 days)
        done_days = [
            date(2026, 11, 28),
            date(2026, 11, 29),
            date(2026, 11, 30),
            date(2026, 12, 1),
            date(2026, 12, 2),
            date(2026, 12, 3),
            date(2026, 12, 4),
            date(2026, 12, 5),
            date(2026, 12, 6),
            date(2026, 12, 7),
        ]
        for d in done_days:
            make_completion(habit, d, "done")
        make_completion(habit, date(2026, 12, 8), "skipped")
        make_completion(habit, date(2026, 12, 9), "skipped")
        # 2026-12-10,11,12 missing

        today = date(2026, 12, 12)

        s7 = stats.period_stat(session, habit, today, 7)
        # 7-day range: 2026-12-06..12
        # done: 06,07 = 2; skipped: 08,09 = 2; expected 7
        assert s7.days == 7
        assert s7.done == 2
        assert s7.skipped == 2
        assert s7.expected == 7
        assert s7.percent == 40  # round(100*2/(7-2)) = round(40.0)

        s15 = stats.period_stat(session, habit, today, 15)
        # done 10, skipped 2, expected 15
        assert s15.done == 10
        assert s15.skipped == 2
        assert s15.expected == 15
        assert s15.percent == 77  # round(100*10/(15-2)) = round(76.92)

        s30 = stats.period_stat(session, habit, today, 30)
        # Range 2026-11-13..2026-12-12 but habit created 2026-11-20
        # expected counts scheduled dates not before creation => 23 days (20..30 Nov = 11, Dec 1..12 = 12)
        assert s30.expected == 23
        assert s30.done == 10
        assert s30.skipped == 2
        assert s30.percent == 48  # round(100*10/(23-2)) = round(47.62)

    def test_times_per_week_expected(self, session, make_habit, make_completion):
        # N times per week, expected = round(N*days/7)
        habit = make_habit(schedule_type="times_per_week", times_per_week=3, created_on=date(2026, 12, 1))
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "done")
        make_completion(habit, date(2026, 12, 3), "skipped")
        today = date(2026, 12, 7)

        s7 = stats.period_stat(session, habit, today, 7)
        assert s7.expected == 3  # round(3*7/7)
        assert s7.done == 2
        assert s7.skipped == 1
        assert s7.percent == 100  # round(100*2/(3-1))

        s15 = stats.period_stat(session, habit, today, 15)
        assert s15.expected == 6  # round(3*15/7)=round(6.43)=6

    def test_percent_none_when_denominator_zero(self, session, make_habit, make_completion):
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 10))
        # All skipped in range.
        make_completion(habit, date(2026, 12, 10), "skipped")
        make_completion(habit, date(2026, 12, 11), "skipped")
        today = date(2026, 12, 11)
        s = stats.period_stat(session, habit, today, 2)
        assert s.percent is None


class TestDayProgress:
    def test_day_progress_uses_visible_habits(self, session, make_habit, make_completion):
        h1 = make_habit(name="A", schedule_type="daily", created_on=date(2026, 12, 1))
        h2 = make_habit(name="B", schedule_type="daily", created_on=date(2026, 12, 1))
        make_habit(name="C", schedule_type="daily", created_on=date(2026, 12, 1))
        make_completion(h1, date(2026, 12, 12), "done")
        make_completion(h2, date(2026, 12, 12), "skipped")

        done, expected = stats.day_progress(session, date(2026, 12, 12))
        assert (done, expected) == (1, 3)

    def test_weekly_closed_habit_not_counted(self, session, make_habit, make_completion):
        # times_per_week habit closed for the week should not be visible/counted.
        habit = make_habit(schedule_type="times_per_week", times_per_week=2, created_on=date(2026, 12, 8))
        make_completion(habit, date(2026, 12, 8), "done")
        make_completion(habit, date(2026, 12, 9), "done")  # closes week
        # On 2026-12-10 the week is already closed, so habit not visible.
        done, expected = stats.day_progress(session, date(2026, 12, 10))
        assert (done, expected) == (0, 0)


class TestBetterThanYesterday:
    def _make_two_days(self, session, make_habit, make_completion, today_done, today_total, y_done, y_total):
        today = date(2026, 12, 12)
        yesterday = date(2026, 12, 11)
        # Create habits for today/yesterday
        for i in range(max(today_total, y_total)):
            h = make_habit(name=f"H{i}", schedule_type="daily", created_on=date(2026, 12, 1))
            if i < y_done:
                make_completion(h, yesterday, "done")
            if i < today_done:
                make_completion(h, today, "done")
        return today

    @freeze_time("2026-12-12 10:00:00")
    def test_all_done_today(self, session, make_habit, make_completion):
        today = self._make_two_days(session, make_habit, make_completion, today_done=3, today_total=3, y_done=2, y_total=3)
        lines = stats.better_than_yesterday(session, today)
        assert len(lines) >= 1
        assert lines[0]["kind"] == "success"
        assert "Все привычки на сегодня выполнены" in lines[0]["text"]

    @freeze_time("2026-12-12 20:30:00")
    def test_late_and_incomplete(self, session, make_habit, make_completion):
        today = self._make_two_days(session, make_habit, make_completion, today_done=1, today_total=3, y_done=3, y_total=3)
        lines = stats.better_than_yesterday(session, today)
        assert lines[0]["kind"] == "fire"
        assert "Ты пропустил сегодня" in lines[0]["text"]

    @freeze_time("2026-12-12 10:00:00")
    def test_worse_than_yesterday(self, session, make_habit, make_completion):
        today = self._make_two_days(session, make_habit, make_completion, today_done=2, today_total=5, y_done=3, y_total=5)
        lines = stats.better_than_yesterday(session, today)
        assert lines[0]["kind"] == "warning"
        assert "Вчера вы сделали 3 из 5 привычек" in lines[0]["text"]
        assert "Сегодня 2 из 5" in lines[0]["text"]

    @freeze_time("2026-12-12 10:00:00")
    def test_better_than_yesterday(self, session, make_habit, make_completion):
        today = self._make_two_days(session, make_habit, make_completion, today_done=4, today_total=5, y_done=3, y_total=5)
        lines = stats.better_than_yesterday(session, today)
        assert lines[0]["kind"] == "success"
        assert "больше, чем вчера" in lines[0]["text"]
        assert "4 из 5" in lines[0]["text"]

    @freeze_time("2026-12-12 10:00:00")
    def test_same_as_yesterday(self, session, make_habit, make_completion):
        today = self._make_two_days(session, make_habit, make_completion, today_done=3, today_total=5, y_done=3, y_total=5)
        lines = stats.better_than_yesterday(session, today)
        assert lines[0]["kind"] == "info"
        assert "Пока идёте ровно, как вчера" in lines[0]["text"]


class TestUsefulCards:
    def test_pages_books_card(self, session, make_habit, make_completion):
        habit = make_habit(
            name="Чтение",
            schedule_type="daily",
            goal_type="numeric",
            target_value=30,
            unit="страниц",
            created_on=date(2026, 12, 1),
        )
        # 10 days * 32 pages = 320 pages => ~2 books
        for day in range(1, 11):
            make_completion(habit, date(2026, 12, day), "done", value=32)
        today = date(2026, 12, 12)

        cards = stats.useful_cards(session, today)
        assert len(cards) >= 1
        pages = cards[0]
        assert pages["key"] == "pages"
        assert pages["value"] == "320"
        assert "2 книги" in pages["text"] or "2 книг" in pages["text"]
        assert pages["caption"] == "За декабрь"

    def test_glasses_liters_card(self, session, make_habit, make_completion):
        habit = make_habit(
            name="Вода",
            schedule_type="daily",
            goal_type="numeric",
            target_value=8,
            unit="стаканов",
            created_on=date(2026, 12, 1),
        )
        # 12 days * 9 glasses = 108 glasses = 27 liters, norm 2*12=24
        for day in range(1, 13):
            make_completion(habit, date(2026, 12, day), "done", value=9)
        today = date(2026, 12, 12)

        cards = stats.useful_cards(session, today)
        assert len(cards) == 1
        card = cards[0]
        assert card["key"] == "glasses"
        assert "27 л" in card["text"]
        assert "на 3 л больше нормы" in card["text"]

    def test_glasses_below_norm(self, session, make_habit, make_completion):
        habit = make_habit(
            name="Вода",
            schedule_type="daily",
            goal_type="numeric",
            target_value=8,
            unit="стаканов",
            created_on=date(2026, 12, 1),
        )
        # 12 days * 4 glasses = 48 glasses = 12 liters; normal = 24 liters.
        for day in range(1, 13):
            make_completion(habit, date(2026, 12, day), "done", value=4)
        today = date(2026, 12, 12)

        card = stats.useful_cards(session, today)[0]
        assert card["key"] == "glasses"
        assert "12 л" in card["text"]
        assert "до нормы осталось 12 л" in card["text"]

    def test_minutes_hours_card(self, session, make_habit, make_completion):
        habit = make_habit(
            name="Учёба",
            schedule_type="daily",
            goal_type="numeric",
            target_value=60,
            unit="минут",
            created_on=date(2026, 12, 1),
        )
        # 5 days * 100 minutes = 500 minutes = 8.3 hours
        for day in range(1, 6):
            make_completion(habit, date(2026, 12, day), "done", value=100)
        today = date(2026, 12, 12)

        cards = stats.useful_cards(session, today)
        assert len(cards) == 1
        card = cards[0]
        assert card["key"] == "minutes"
        assert "500" in card["text"]
        assert "8 часов свободного времени" in card["text"]

    def test_hours_average_card(self, session, make_habit, make_completion):
        habit = make_habit(
            name="Сон",
            schedule_type="daily",
            goal_type="numeric",
            target_value=8,
            unit="часов",
            created_on=date(2026, 12, 1),
        )
        # 5 days * 8 hours = 40 hours; average over 12 days = 3.3 hours.
        for day in range(1, 6):
            make_completion(habit, date(2026, 12, day), "done", value=8)
        today = date(2026, 12, 12)

        card = stats.useful_cards(session, today)[0]
        assert card["key"] == "hours"
        assert "В среднем 3,3 часа в день — хороший результат." == card["text"]

    def test_no_data_returns_empty(self, session, make_habit):
        make_habit(name="Пусто", schedule_type="daily", created_on=date(2026, 12, 1))
        cards = stats.useful_cards(session, date(2026, 12, 12))
        assert cards == []

    def test_binary_only_returns_total_marks(self, session, make_habit, make_completion):
        habit = make_habit(name="Зарядка", schedule_type="daily", created_on=date(2026, 12, 1))
        for day in range(1, 6):
            make_completion(habit, date(2026, 12, day), "done")
        today = date(2026, 12, 12)
        cards = stats.useful_cards(session, today)
        assert len(cards) == 1
        assert cards[0]["key"] == "total"
        assert "5 отметок" in cards[0]["text"]


class TestArchiveExclusion:
    def test_archived_excluded_from_day_progress_and_better_than_yesterday(self, session, make_habit, make_completion):
        active = make_habit(name="Активная", schedule_type="daily", created_on=date(2026, 12, 1))
        archived = make_habit(name="Архивная", schedule_type="daily", created_on=date(2026, 12, 1), is_archived=True)
        make_completion(active, date(2026, 12, 12), "done")
        make_completion(archived, date(2026, 12, 12), "done")

        done, expected = stats.day_progress(session, date(2026, 12, 12))
        assert (done, expected) == (1, 1)

    def test_archived_excluded_from_useful_cards(self, session, make_habit, make_completion):
        active = make_habit(
            name="Чтение",
            schedule_type="daily",
            goal_type="numeric",
            target_value=30,
            unit="страниц",
            created_on=date(2026, 12, 1),
        )
        archived = make_habit(
            name="Старое чтение",
            schedule_type="daily",
            goal_type="numeric",
            target_value=30,
            unit="страниц",
            created_on=date(2026, 12, 1),
            is_archived=True,
        )
        make_completion(active, date(2026, 12, 1), "done", value=100)
        make_completion(archived, date(2026, 12, 1), "done", value=900)

        card = stats.useful_cards(session, date(2026, 12, 12))[0]
        assert card["key"] == "pages"
        assert card["value"] == "100"

    @freeze_time("2026-12-12 10:00:00")
    def test_archived_not_counted_in_yesterday_compare(self, session, make_habit, make_completion):
        today = date(2026, 12, 12)
        yesterday = date(2026, 12, 11)
        active = make_habit(name="Активная", schedule_type="daily", created_on=date(2026, 12, 1))
        archived = make_habit(name="Архивная", schedule_type="daily", created_on=date(2026, 12, 1), is_archived=True)
        make_completion(active, today, "done")
        make_completion(active, yesterday, "done")
        # archived has no completions, but should not inflate denominator
        lines = stats.better_than_yesterday(session, today)
        assert lines[0]["kind"] == "success"
        assert "Все привычки на сегодня выполнены" in lines[0]["text"]
