# AGENTS.md — Трекер привычек (демо по spec.md)

## Python on this machine (Windows — обязательно, не удалять)

- `python` и `python3` → Python 3.14.6 (Python Install Manager; shim
  `C:\Users\MSI\AppData\Local\Python\bin`). При ошибках вызова сначала проверяй
  `python -c "import sys; print(sys.executable)"` — не переустанавливай Python.
- Проектный интерпретатор: `.venv\Scripts\python.exe`
  (Windows: `Scripts\`, не `bin\`; активация в Git Bash: `source .venv/Scripts/activate`).
- `pip` вызывай только как `python -m pip`.
- Если `python` недоступен — используй `py`. Python из Microsoft Store не ставить.
- Новые окружения — через uv: `uv venv`, `uv run`.

## Проект

Демо-версия личного трекера привычек по `spec.md` v1.1 и `PLAN.md`.
Без авторизации, один пользователь, русский язык. Работает по слоям:
роут → Pydantic-валидация → сервис (бизнес-логика) → шаблон.

## Команды

```bash
# Все команды — через venv (не активируя):
.venv/Scripts/python.exe -m pytest -q          # тесты (pytest.ini в корне)
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
.venv/Scripts/python.exe seed.py               # сид демо-данных
.venv/Scripts/python.exe seed.py --reset       # сброс + пересев
```

- Тесты изолированы: `tests/conftest.py` ставит `DATABASE_URL=sqlite:///./data/test_suite.db`
  и `SEED_ON_START=false`. Не менять глобальные env внутри тестов.
- Перед коммитом/приёмкой всегда запускать полный `pytest`, а не отдельные файлы.

## Архитектура (не нарушать)

- `app/services/*` — единственный источник бизнес-логики (раздел 9 spec.md).
  В шаблонах и роутерах логику не дублировать: роутер только собирает контекст.
- Формулы: серии — 9.4, проценты — 9.5 (`done / (expected − skipped)`),
  «Лучше, чем вчера» — 9.6, польза — 9.7, календарь — 9.8.
- Маршруты и HTMX-контракт — раздел 6 spec.md: POST работает и как обычная форма
  (303 redirect), и как HTMX-фрагмент (`#habit-row-{id}` + OOB-блоки).
- Даты: «сегодня» всегда через `app.config.local_today()` (таймзона `APP_TIMEZONE`).
  Никаких `date.today()` в коде приложения.
- Шаблоны наследуют `base.html`; общие куски — `app/templates/partials/`.
- Иконки — через макросы `app/templates/macros/icons.html`; эмодзи — только контентные.

## Фронтенд

- Стили: `static/css/app.css` с дизайн-токенами (CSS-переменные, раздел 11.1).
  Новые стили добавлять в существующие секции, цвета — только токенами.
- JS: `static/js/app.js` (тема, навигация, меню, тосты, `App.chartTheme()`).
  Page-specific скрипты — в `{% block scripts %}` страницы.
- Графики: Chart.js 4 (vendor в `static/vendor/`). Цвета брать из
  `App.cssVar()/App.chartTheme()`, перерисовка по событию `themechange`.
- Тап-зоны ≥ 44×44 px, нет горизонтального скролла на 360 px, `aria`-атрибуты у интерактива.

## Тесты

- Сервисная логика — прямые вызовы с фикстурой `session` + фабриками
  `make_habit`/`make_completion` из `conftest.py`.
- HTTP-проверки — `TestClient(app)` с фикстурой `client` (см. conftest.py);
  статус-коды + ключевые строки разметки, без скриншотов.
- Свободные даты «сегодня» — фикстурой `freeze`/freezegun, а не пересадкой данных.

## Границы демо

Не добавлять: авторизацию, мультипользовательность, реальные push, офлайн-режим,
экспорт данных, удаление категорий, i18n, Alembic, CDN-зависимости в рантайме.
