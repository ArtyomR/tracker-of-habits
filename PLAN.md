# План реализации демо «Трекер привычек» (по spec.md)

Дата: 12.12.2026 · Основание: `spec.md` v1.1

## Принципы

- Стек строго по разделу 4: Python 3.12, FastAPI, Jinja2, HTMX 2, Alpine.js 3, Chart.js 4, Tailwind (Play CDN локально) + `app.css`, SQLite + SQLAlchemy 2, Pydantic 2.
- Слои: роут → Pydantic-валидация → сервис (бизнес-логика) → шаблон. Логика не дублируется в шаблонах.
- Каждый POST работает и как обычная форма (redirect), и как HTMX-фрагмент.
- Один источник правды для расчётов: `app/services/*`. Все страницы используют одни и те же функции.
- После каждого этапа: код-ревью + прогон pytest + проверка страниц в браузере.

## Контракты (фиксируются до параллельной работы)

### Модели (`app/models.py`)
`Category`, `Habit`, `Completion` — ровно по разделу 10.

### Сервисы
| Модуль | Публичный API |
|---|---|
| `services/dates.py` | `format_date_ru`, `format_month_ru`, `format_short_date`, `greeting`, `plural`, `weekday_short` |
| `services/schedule.py` | `week_start`, `week_end`, `is_scheduled_day`, `scheduled_dates`, `habit_created_date`, `load_completions`, `week_counts`, `week_is_closed`, `habits_for_day`, `week_progress`, `schedule_label` |
| `services/completions.py` | `get_completion`, `toggle_binary`, `set_numeric`, `toggle_skip`, `clear_completion`, `skips_used`, `skips_left`, `can_skip`, `month_bounds` |
| `services/streaks.py` | `current_streak`, `best_streak`, `previous_streak`, `streak_unit`, `streak_label` |
| `services/stats.py` | `day_progress`, `period_stat`, `useful_cards`, `better_than_yesterday`, `calendar_month`, `day_details`, `habit_stats`, `overall_stats` |
| `services/demo.py` | `seed_demo_data(session, today)`, `reset_demo_data(engine)` |

### HTMX-контракт
- `POST /completions/toggle|value|skip` принимают `habit_id`, `date`, `view` (`today|calendar|day`), возвращают:
  - строку привычки `#habit-row-{id}` (outerHTML),
  - OOB-блоки: `#day-progress`, `#insights` (если есть на странице), `#calendar-panel` (для `view=calendar`), `#toasts`.
- Все формы имеют fallback-POST с `303` redirect.

### Шаблоны
- `base.html` — каркас, сайдбар, мобильная шапка, таббар, темы, тосты.
- `partials/habit_row.html`, `partials/day_progress.html`, `partials/insights.html`, `partials/heatmap.html`, `partials/calendar_panel.html`, `partials/flash.html` — общие для страниц.

## Этапы

### Этап 0. Каркас (агент: ведущий)
`pyproject/requirements`, `config`, `db`, `models`, `utils`, `dates/schedule/completions`, `schemas`, `base.html`, `app.css`, `app.js`, vendor-ассеты, `main.py` со всеми роутами-заглушками, `/healthz`, 404/500.
**Приёмка:** `uvicorn app.main:app` поднимается, `/healthz` = 200, `/` и `/today` отдают каркас.

### Этап 1. Данные, логика, инфраструктура, лендинг (4 агента параллельно)
- **A. Демо-данные** — `services/demo.py`, `seed.py`, `tests/test_demo.py`: 9 категорий, 10 привычек, 60 дней истории, детерминированно (seed=42), идемпотентно, сценарий «сегодня» из 12.3.
- **B. Серии и статистика** — `services/streaks.py`, `services/stats.py`, `tests/test_streaks.py`, `tests/test_stats.py`.
- **C. Инфраструктура** — `Dockerfile`, `railway.json`, `README.md`, `.env.example`, `.dockerignore`, `.gitignore`.
- **D. Лендинг + PWA + 404** — `templates/landing.html`, `templates/404.html`, `static/img/*` (SVG-макеты), `static/manifest.webmanifest`, `static/sw.js`, `/` и `/404` в `routers/pages.py`.
**После этапа:** код-ревью, pytest, визуальная проверка лендинга 360/1440/1920.

### Этап 2. Экраны трекера (4 агента параллельно)
- **E. «Сегодня» + partials** — `routers/pages.py` (today), `routers/partials.py`, шаблоны today + partials, прогресс, инсайты, пропуски, числовые привычки.
- **F. Привычки** — `routers/habits.py`, `templates/habits/*`, фильтры, серии, архив, удаление.
- **G. Категории** — `routers/categories.py`, `templates/categories/*`, CRUD, дубли.
- **H. Календарь** — `routers/calendar.py`, `templates/calendar.html`, теплокарта, панель дня, правка истории.
**После этапа:** код-ревью, pytest, ручные сценарии S1–S3, S5.

### Этап 3. Статистика (2 агента параллельно)
- **I. Статистика привычки** — `templates/stats/habit.html`, Chart.js, 7/15/30, дни/недели, таблица недель.
- **J. Общая статистика** — `templates/stats/overall.html`, KPI, топ-3, лучшие периоды, 4 графика.
**После этапа:** код-ревью, pytest, сверка цифр с календарём.

### Этап 4. Интеграция и приёмка
- Сквозные тесты (`tests/test_e2e.py`), 404/healthcheck/валидация/удаление/архив.
- Проверка адаптива 360/390/414/768/1024/1440/1920, обе навигации, обе темы.
- Прогон приёмочного чек-листа 14.2, README, Docker-сборка.
**После этапа:** финальное код-ревью, отчёт.

## Критерии готовности

1. Все маршруты раздела 6 отвечают 200/303/404/422 по назначению.
2. Расчёты серий, пропусков, процентов и пользы совпадают с разделом 9.
3. `pytest` зелёный.
4. Нет горизонтального скролла на 360 px, работает 1920 px.
5. Обе темы и оба варианта мобильной навигации с сохранением в `localStorage`.
6. Docker + Railway-конфиг, README с локальным запуском.
