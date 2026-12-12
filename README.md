# Трекер привычек — демо

Рабочий веб-прототип личного трекера привычек: дашборд «Сегодня», серии и пропуски, гибкие расписания, календарь-теплокарта, статистика, светлая и тёмная темы, две мобильные навигации. Демо сделано для проверки сценариев и визуала, а не для продакшна: **без авторизации**, с общим демо-стендом и демонстрационными данными.

Полное описание требований — в [`spec.md`](spec.md).

## Скриншоты

Как это выглядит в интерфейсе — те же экраны, что и в разделе «Пример дашборда» на лендинге.

<table>
  <tr>
    <td width="66%"><img src="static/img/shot-today-desktop.svg" alt="Экран «Сегодня» на десктопе: список привычек, прогресс дня и карточки пользы"></td>
    <td width="34%"><img src="static/img/shot-today-mobile.svg" alt="Экран «Сегодня» на смартфоне: привычки дня и прогресс в мобильном интерфейсе"></td>
  </tr>
  <tr>
    <td colspan="2"><img src="static/img/shot-stats.svg" alt="Экран статистики: показатели, график активности и теплокарта" width="100%"></td>
  </tr>
</table>

<p><em>Слева направо: «Сегодня» на десктопе, «Сегодня» на смартфоне, «Статистика».</em></p>

## Стек

| Слой | Решение |
|---|---|
| Язык | Python 3.12 |
| Веб-фреймворк | FastAPI |
| Шаблоны | Jinja2 |
| Интерактивность | HTMX 2, Alpine.js 3 |
| Графики | Chart.js 4 |
| Стили | Tailwind (файл из `static/vendor/`) + `static/css/app.css` с дизайн-токенами |
| БД | SQLite + SQLAlchemy 2 |
| Валидация | Pydantic 2 |
| Сервер | Uvicorn |
| Тесты | pytest + freezegun |
| Контейнер и хостинг | Docker, Railway + volume |

Библиотеки фронтенда подключены локально из `static/vendor/` — **Tailwind не тянется с CDN в рантайме**, страница работает без внешней сети (кроме шрифтов/system-ui).

## Структура проекта

```
app/
  main.py              # создание FastAPI-приложения, lifespan, ошибки, статика
  config.py            # переменные окружения, таймзона, пути
  db.py                # engine, SessionLocal, init_db (create_all)
  models.py            # SQLAlchemy-модели Category / Habit / Completion
  schemas.py           # Pydantic-схемы форм
  templating.py        # настройка Jinja2 и общих фильтров
  utils.py             # вспомогательные функции
  services/*.py        # бизнес-логика: dates, schedule, completions, streaks, stats, demo
  routers/*.py         # pages, today, habits, categories, calendar, stats, partials
  templates/**         # base, landing, today, habits/, categories/, stats/, partials/, macros/
static/
  css/app.css
  js/app.js
  vendor/              # htmx, alpine, chart.js, tailwind — локальные копии
  img/                 # favicon и иконки PWA
  manifest.webmanifest
  sw.js
seed.py                # ручной сид и сброс демо-данных
tests/                 # pytest: conftest и тесты логики
Dockerfile
railway.json
.dockerignore
.env.example
requirements.txt
pytest.ini
spec.md
```

## Локальный запуск

Требуется Python 3.12.

```bash
python -m venv .venv
.venv\Scripts\activate         # Windows
# source .venv/bin/activate    # Linux / macOS
pip install -r requirements.txt
python seed.py                 # заполнить БД демо-данными (если пусто)
uvicorn app.main:app --reload
```

Приложение: <http://127.0.0.1:8000>. Проверка здоровья: <http://127.0.0.1:8000/healthz>.

- SQLite-файл по умолчанию — `./data/app.db`; каталог `data/` создаётся автоматически.
- При `SEED_ON_START=true` приложение само сидирует **пустую** БД при старте; `python seed.py` нужен для явного сида перед запуском или после сброса.
- Переменные окружения можно не задавать — у всех есть значения по умолчанию. Чтобы использовать `.env`, скопируйте `.env.example` в `.env` и запустите `uvicorn app.main:app --reload --env-file .env` (приложение не читает `.env` само).
- Проект не требует Node.js и сборки фронтенда.

## Тесты

```bash
pytest
```

Конфигурация — в `pytest.ini` (`testpaths = tests`). Тесты используют изолированную SQLite-БД (см. `tests/conftest.py`) и не трогают `data/app.db`.

## Сброс демо-данных

Два равнозначных способа.

**Локально, из консоли:**

```bash
python seed.py --reset
```

**Через HTTP (работает и на Railway):**

```bash
curl -X POST http://127.0.0.1:8000/admin/reset \
  -H "X-Demo-Token: change-me"
```

PowerShell:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/admin/reset `
  -Headers @{ "X-Demo-Token" = "change-me" }
```

Токен берётся из `DEMO_RESET_TOKEN`. Если переменная пуста, сброс полностью отключён (403 на любой токен). На публичном стенде задайте длинный случайный секрет и не выводите его в интерфейсе.

После сброса создаются 9 категорий, 10 привычек и 60 дней истории; даты считаются относительно текущего дня.

## Docker

Образ: `python:3.12-slim`, запуск от непривилегированного пользователя, healthcheck на `/healthz`, `EXPOSE 8000`.

```bash
docker build -t tracker-of-habits .
docker run --rm -p 8000:8000 \
  -e DEMO_RESET_TOKEN=change-me \
  -v tracker_data:/data \
  tracker-of-habits
```

Открыть <http://127.0.0.1:8000>.

- В образе `DATABASE_URL=sqlite:////data/app.db`, поэтому база всегда лежит в `/data`. Именно туда монтируется volume.
- Каталог `/data` создан в образе и принадлежит пользователю приложения (UID 10001).
- Named volume `tracker_data` сохраняет данные между перезапусками контейнера. Удалить его: `docker volume rm tracker_data`.
- Переопределить параметры можно через `-e`: например, `-e APP_TIMEZONE=Europe/Berlin`, `-e SEED_ON_START=false`.
- Тесты копируются в образ (`/app/tests`), но на запуск не влияют. Запуск тестов в контейнере: `docker run --rm tracker-of-habits python -m pytest`.
- `.venv`, `data/`, `.git`, `.env` и локальные `*.db` в образ не попадают (`.dockerignore`).

## Деплой на Railway

1. **Репозиторий.** Запушьте проект на GitHub. `Dockerfile` и `railway.json` должны лежать в корне репозитория.
2. **Проект.** В Railway: *New Project → Deploy from GitHub repo* → выберите репозиторий. Railway прочитает `railway.json` и соберёт образ через Dockerfile (builder `DOCKERFILE`).
3. **Volume.** Откройте сервис → *Volumes* → *Add Volume* (или *Attach Volume*) → mount path **`/data`**. Volume требует платного плана Railway. **Без volume данные теряются при каждом редеплое** — контейнерный слой эфемерный.
4. **Переменные.** *Variables* → добавьте:
   - `DATABASE_URL=sqlite:////data/app.db` — четыре слэша, абсолютный путь к файлу на volume;
   - `APP_TIMEZONE=Europe/Moscow`;
   - `APP_ENV=production`;
   - `DEMO_RESET_TOKEN=<длинный случайный секрет>`;
   - `SEED_ON_START=true`;
   - `BASE_URL=https://<домен>.up.railway.app` — после генерации домена (можно и пустым).
   `PORT` Railway задаёт сам, вручную добавлять не нужно.
5. **Healthcheck.** Уже прописан в `railway.json`: путь `/healthz`, таймаут 120 с, рестарт `ON_FAILURE`, 1 реплика. Эндпоинт отдаёт 200 и выполняет `SELECT 1` к БД. В UI убедитесь, что *Healthcheck Path* = `/healthz`.
6. **Домен.** *Settings → Networking → Generate Domain*. Откройте выданный URL, проверьте `/healthz`, лендинг и `/today`; после этого при желании впишите домен в `BASE_URL` и передеплойте.
7. **Первый запуск.** Схема создаётся автоматически (`create_all`), пустая БД сидируется демо-данными. Повторные деплои данные сохраняют, пока volume на месте.
8. **Проверка сохранности.** Поставьте отметку, сделайте редеплой, убедитесь, что отметка осталась. Если данные исчезли — volume не смонтирован или путь отличается от `/data`.

Если volume смонтирован с правами `root` и приложение не может писать в `/data`, для демо можно временно запустить контейнер от root, задав переменную Railway `RAILWAY_RUN_UID=0`. Это ослабляет изоляцию — используйте только как обходной путь.

## Переменные окружения

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `APP_ENV` | `development` | Режим приложения: `development` / `production` |
| `APP_TIMEZONE` | `Europe/Moscow` | Таймзона расчёта «сегодня» |
| `DATABASE_URL` | `sqlite:///./data/app.db` | Подключение к БД; на Railway — `sqlite:////data/app.db` |
| `PORT` | `8000` | Порт Uvicorn; на Railway задаётся платформой |
| `DEMO_RESET_TOKEN` | пусто | Токен `X-Demo-Token` для `POST /admin/reset`; пусто — сброс отключён |
| `SEED_ON_START` | `true` | Сидировать демо-данные при старте, если БД пуста |
| `BASE_URL` | пусто | Абсолютные ссылки и OG-теги; на Railway — публичный домен |

Шаблон со всеми значениями и комментариями — `.env.example`.

## Маршруты

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/` | Лендинг |
| GET | `/today?date=YYYY-MM-DD` | Дашборд на дату |
| GET | `/habits?status=active\|archived\|all&category=ID` | Список привычек и фильтры |
| GET | `/habits/new`, `/habits/{id}/edit` | Форма привычки |
| POST | `/habits`, `/habits/{id}` | Создание и обновление |
| POST | `/habits/{id}/archive`, `/unarchive`, `/delete` | Архив и удаление |
| GET | `/categories`, `/categories/new`, `/categories/{id}/edit` | Категории |
| POST | `/categories`, `/categories/{id}` | Создание и обновление категории |
| GET | `/calendar?month=YYYY-MM` | Календарь-теплокарта |
| GET | `/stats` | Общая статистика |
| GET | `/stats/habits/{id}?period=7\|15\|30` | Статистика привычки |
| POST | `/completions/toggle`, `/completions/value`, `/completions/skip` | Отметки, значения, пропуски (HTMX и обычные формы) |
| GET | `/healthz` | Healthcheck: 200 + `SELECT 1` |
| POST | `/admin/reset` | Сброс демо по `X-Demo-Token` |
| GET | `/manifest.webmanifest`, `/sw.js` | PWA-манифест и service worker |
| — | любой неизвестный путь | HTML-страница 404 |

## Как устроена бизнес-логика

Слои: **роут → Pydantic-валидация → сервис → шаблон**. Роуты не считают серии и проценты, шаблоны не дублируют формулы — всё в `app/services/`.

| Модуль | Ответственность |
|---|---|
| `services/dates.py` | Русские даты и месяцы, приветствие по времени, склонения, короткие подписи |
| `services/schedule.py` | Типы расписаний `daily` / `weekdays` / `times_per_week`, «запланирована ли привычка на дату», список дат, недельные счётчики, подписи расписания |
| `services/completions.py` | Статусы `done` / `partial` / `skipped`, переключение бинарных, числовые значения, пропуски и их месячный лимит |
| `services/streaks.py` | Текущая и лучшая серия: дни для `daily`/`weekdays`, недели для `times_per_week`; пропуск серию не рвёт |
| `services/stats.py` | Прогресс дня, проценты за 7/15/30 дней, «Лучше, чем вчера», «Польза в цифрах», календарь, статистика привычки и общая |
| `services/demo.py` | Детерминированный сид (seed=42): 9 категорий, 10 привычек, 60 дней истории; идемпотентная генерация и сброс |

Ключевые правила:

- «Сегодня» считается на сервере в `APP_TIMEZONE`; будущие даты запрещены.
- В прогресс и проценты идут только `done`; `partial` отображается, но выполнением не считается; `skipped` исключается из знаменателя.
- Пропуск не прерывает серию, списывает 1 из лимита календарного месяца и может закрывать недельную цель `times_per_week`.
- «N раз в неделю» показывается, пока недельная цель не набрана; после — скрывается до понедельника. Неделя начинается с понедельника.
- Архивные привычки исчезают из «Сегодня», текущих серий и активных счётчиков, но остаются в исторических итогах.
- Удаление привычки каскадно удаляет отметки; категории не удаляются.
- Схема БД создаётся через `create_all`; Alembic и миграции в демо не используются.
- `numReplicas: 1`: SQLite и один volume не рассчитаны на горизонтальное масштабирование.

## Ограничения демо

- **Публичный стенд без авторизации.** Любой посетитель видит и меняет одни и те же данные. Это осознанное решение для демо; для восстановления есть токен-сброс `POST /admin/reset` и, при желании, внешний cron (Railway Cron / GitHub Actions), который вызывает его раз в сутки или неделю.
- **Volume на Railway платный.** **Без volume данные теряются при редеплое.** При потере volume стенд просто пересеивается демо-данными.
- **Push-уведомления не отправляются.** Время напоминания хранится и отображается в форме и карточке, но доставки нет.
- **Офлайн-режима нет.** PWA-манифест и кэш статики/service worker есть, но изменения данных требуют сети; офлайн-очередь не реализована.
- **SQLite.** Достаточно для одного пользователя и демо; для реальной нагрузки нужен Postgres.
- **Демо-даты.** История сидируется относительно даты запуска. Долго живущий стенд без сброса может показывать менее аккуратные серии «сегодня» — периодически сбрасывайте демо.
- **Tailwind.** Подключён локальной копией Play-сборки из `static/vendor/tailwind.js`. Для продакшна CSS нужно собрать заранее; для демо это допустимо.
- **Только русский язык**, без i18n, экспорта, платёжки и админ-панели.

## Проверка после запуска

```bash
curl http://127.0.0.1:8000/healthz
# {"status":"ok","date":"..."}
```

Затем: лендинг → «Открыть трекер» → отметка привычки → `/calendar` → `/stats` → проверить 360 px и 1920 px, обе темы и оба варианта мобильной навигации.
