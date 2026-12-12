from __future__ import annotations

from datetime import date

from app.services import streaks


class TestStreaksDailyWeekdays:
    def test_example_1_unfinished_today_does_not_break(self, session, make_habit, make_completion):
        # Пн, Вт, Ср выполнены, Чт ещё не отмечен -> 3
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 7))
        make_completion(habit, date(2026, 12, 7), "done")   # Пн
        make_completion(habit, date(2026, 12, 8), "done")   # Вт
        make_completion(habit, date(2026, 12, 9), "done")   # Ср
        today = date(2026, 12, 10)  # Чт, не отмечен

        assert streaks.current_streak(session, habit, today) == 3

    def test_example_2_skip_does_not_break_or_increment(self, session, make_habit, make_completion):
        # Пн выполнен, Вт пропуск, Ср выполнен -> 2
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 7))
        make_completion(habit, date(2026, 12, 7), "done")     # Пн
        make_completion(habit, date(2026, 12, 8), "skipped")  # Вт
        make_completion(habit, date(2026, 12, 9), "done")     # Ср
        today = date(2026, 12, 9)

        assert streaks.current_streak(session, habit, today) == 2

    def test_example_3_missing_record_breaks(self, session, make_habit, make_completion):
        # Пн выполнен, Вт пропущен (нет записи), Ср выполнен -> 1
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 7))
        make_completion(habit, date(2026, 12, 7), "done")  # Пн
        # Вт (2026-12-08) — нет записи
        make_completion(habit, date(2026, 12, 9), "done")  # Ср
        today = date(2026, 12, 9)

        assert streaks.current_streak(session, habit, today) == 1

    def test_example_4_weekdays_schedule_unfinished_today(self, session, make_habit, make_completion):
        # Пн/Ср/Пт — расписание, Пн и Ср выполнены, Пт не отмечен -> 2
        habit = make_habit(
            schedule_type="weekdays",
            weekdays="1,3,5",
            created_on=date(2026, 12, 7),
        )
        make_completion(habit, date(2026, 12, 7), "done")   # Пн
        make_completion(habit, date(2026, 12, 9), "done")   # Ср
        today = date(2026, 12, 11)  # Пт, не отмечен

        assert streaks.current_streak(session, habit, today) == 2

    def test_example_4_day_after_schedule_missed(self, session, make_habit, make_completion):
        # Сегодня уже суббота: пятница — ПРОШЛАЯ запланированная дата без
        # отметки, по правилу 9.4 «пропуск записи → серия останавливается».
        # Списание касается только СЕГОДНЯШНЕЙ незавершённой даты.
        habit = make_habit(
            schedule_type="weekdays",
            weekdays="1,3,5",
            created_on=date(2026, 12, 7),
        )
        make_completion(habit, date(2026, 12, 7), "done")   # Пн
        make_completion(habit, date(2026, 12, 9), "done")   # Ср
        today = date(2026, 12, 12)  # Сб, Пт (11.12) не отмечен

        assert streaks.current_streak(session, habit, today) == 0
        assert streaks.previous_streak(session, habit, today) == 2

    def test_missed_yesterday_breaks_current_streak(self, session, make_habit, make_completion):
        # Пн-Ср выполнены, Чт пропущен (нет записи), сегодня Пт не отмечен -> 0.
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 7))
        make_completion(habit, date(2026, 12, 7), "done")
        make_completion(habit, date(2026, 12, 8), "done")
        make_completion(habit, date(2026, 12, 9), "done")
        today = date(2026, 12, 11)

        assert streaks.current_streak(session, habit, today) == 0
        assert streaks.previous_streak(session, habit, today) == 3
        assert streaks.best_streak(session, habit, today) == 3

    def test_previous_and_best_streak(self, session, make_habit, make_completion):
        # Текущая серия 2, перед ней разрыв, перед разрывом серия 3.
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 1))
        # Предыдущая серия: 1,2,3 дек
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "done")
        make_completion(habit, date(2026, 12, 3), "done")
        # Разрыв 4 дек
        # Текущая серия: 5,6 дек
        make_completion(habit, date(2026, 12, 5), "done")
        make_completion(habit, date(2026, 12, 6), "done")
        today = date(2026, 12, 6)

        assert streaks.current_streak(session, habit, today) == 2
        assert streaks.previous_streak(session, habit, today) == 3
        assert streaks.best_streak(session, habit, today) == 3

    def test_skip_chain_does_not_break(self, session, make_habit, make_completion):
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 1))
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "skipped")
        make_completion(habit, date(2026, 12, 3), "skipped")
        make_completion(habit, date(2026, 12, 4), "done")
        today = date(2026, 12, 4)

        assert streaks.current_streak(session, habit, today) == 2

    def test_today_done_counts(self, session, make_habit, make_completion):
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 10))
        make_completion(habit, date(2026, 12, 10), "done")
        make_completion(habit, date(2026, 12, 11), "done")
        today = date(2026, 12, 11)

        assert streaks.current_streak(session, habit, today) == 2

    def test_creation_boundary(self, session, make_habit, make_completion):
        # Привычка создана 10 декабря — дни до создания не считаются разрывом.
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 10))
        make_completion(habit, date(2026, 12, 10), "done")
        make_completion(habit, date(2026, 12, 11), "done")
        today = date(2026, 12, 11)

        assert streaks.current_streak(session, habit, today) == 2
        assert streaks.best_streak(session, habit, today) == 2

    def test_editing_past_day_changes_streak(self, session, make_habit, make_completion):
        habit = make_habit(schedule_type="daily", created_on=date(2026, 12, 1))
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "done")
        # 3 декабря пропущен
        make_completion(habit, date(2026, 12, 4), "done")
        today = date(2026, 12, 4)
        assert streaks.current_streak(session, habit, today) == 1

        # Правим прошлый день: отмечаем 3 декабря как done.
        make_completion(habit, date(2026, 12, 3), "done")
        # Нужно сбросить кэш сессии/обновить состояние.
        session.expire_all()
        assert streaks.current_streak(session, habit, today) == 4

    def test_streak_label_days(self, session, make_habit):
        habit = make_habit(schedule_type="daily")
        assert streaks.streak_unit(habit) == "days"
        assert streaks.streak_label(habit, 12) == "12 дней подряд"
        assert streaks.streak_label(habit, 1) == "1 день подряд"
        assert streaks.streak_label(habit, 2) == "2 дня подряд"

    def test_streak_label_weeks(self, session, make_habit):
        habit = make_habit(schedule_type="times_per_week", times_per_week=3)
        assert streaks.streak_unit(habit) == "weeks"
        assert streaks.streak_label(habit, 4) == "4 недели подряд"
        assert streaks.streak_label(habit, 1) == "1 неделя подряд"


class TestStreaksTimesPerWeek:
    def test_weekly_streak_counts_consecutive_successful_weeks(self, session, make_habit, make_completion):
        # 3 раза в неделю. Последние 2 полные недели успешны, текущая незакрыта.
        habit = make_habit(schedule_type="times_per_week", times_per_week=3, created_on=date(2026, 11, 24))
        # Неделя 2026-11-24 (Пн) .. 30: 3 выполнения
        make_completion(habit, date(2026, 11, 24), "done")
        make_completion(habit, date(2026, 11, 25), "done")
        make_completion(habit, date(2026, 11, 26), "done")
        # Неделя 2026-12-01 .. 07: 3 выполнения
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "done")
        make_completion(habit, date(2026, 12, 3), "done")
        # Текущая неделя 2026-12-08 .. 14: только 1 выполнение (незакрыта)
        make_completion(habit, date(2026, 12, 8), "done")
        today = date(2026, 12, 12)  # Сб

        assert streaks.current_streak(session, habit, today) == 2
        assert streaks.best_streak(session, habit, today) == 2

    def test_weekly_current_week_closed_counts(self, session, make_habit, make_completion):
        habit = make_habit(schedule_type="times_per_week", times_per_week=2, created_on=date(2026, 12, 1))
        # Прошлая неделя 1-7 дек успешна
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "done")
        # Текущая неделя 8-14 дек закрыта (2 выполнения)
        make_completion(habit, date(2026, 12, 8), "done")
        make_completion(habit, date(2026, 12, 9), "done")
        today = date(2026, 12, 10)

        assert streaks.current_streak(session, habit, today) == 2

    def test_weekly_skip_counts_toward_success(self, session, make_habit, make_completion):
        habit = make_habit(schedule_type="times_per_week", times_per_week=3, created_on=date(2026, 12, 1))
        # Неделя успешна: 2 done + 1 skipped >= 3
        make_completion(habit, date(2026, 12, 1), "done")
        make_completion(habit, date(2026, 12, 2), "skipped")
        make_completion(habit, date(2026, 12, 3), "done")
        today = date(2026, 12, 7)

        assert streaks.current_streak(session, habit, today) == 1

    def test_weekly_broken_week_resets(self, session, make_habit, make_completion):
        habit = make_habit(schedule_type="times_per_week", times_per_week=2, created_on=date(2026, 11, 24))
        # Неделя 24-30 ноя успешна
        make_completion(habit, date(2026, 11, 24), "done")
        make_completion(habit, date(2026, 11, 25), "done")
        # Неделя 1-7 дек НЕ успешна (только 1)
        make_completion(habit, date(2026, 12, 1), "done")
        # Неделя 8-14 дек успешна
        make_completion(habit, date(2026, 12, 8), "done")
        make_completion(habit, date(2026, 12, 9), "done")
        today = date(2026, 12, 10)

        assert streaks.current_streak(session, habit, today) == 1
        assert streaks.best_streak(session, habit, today) == 1
        assert streaks.previous_streak(session, habit, today) == 1

    def test_weekly_previous_streak(self, session, make_habit, make_completion):
        habit = make_habit(schedule_type="times_per_week", times_per_week=1, created_on=date(2026, 11, 17))
        # Неделя 17-23 ноя: успех
        make_completion(habit, date(2026, 11, 17), "done")
        # Неделя 24-30 ноя: успех
        make_completion(habit, date(2026, 11, 24), "done")
        # Неделя 1-7 дек: провал (нет отметок)
        # Неделя 8-14 дек: успех (текущая)
        make_completion(habit, date(2026, 12, 8), "done")
        today = date(2026, 12, 12)

        assert streaks.current_streak(session, habit, today) == 1
        assert streaks.previous_streak(session, habit, today) == 2
        assert streaks.best_streak(session, habit, today) == 2
