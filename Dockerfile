# syntax=docker/dockerfile:1
# Демо «Трекер привычек» — образ для локального запуска и Railway (spec, 13.3).
FROM python:3.12-slim

# Логи uvicorn сразу в stdout, без .pyc, без кэша pip.
# DATABASE_URL по умолчанию указывает на /data — туда монтируется volume Railway.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATABASE_URL=sqlite:////data/app.db \
    PORT=8000

WORKDIR /app

# Непривилегированный пользователь + каталог /data (точка монтирования volume).
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app \
        --create-home --home-dir /home/app --shell /usr/sbin/nologin app \
    && mkdir -p /data /app/data \
    && chown -R app:app /data /app

# Зависимости отдельным слоем: пересобираются только при изменении requirements.txt.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Код приложения, статика и тесты (тесты не мешают рантайму).
COPY --chown=app:app app ./app
COPY --chown=app:app static ./static
COPY --chown=app:app tests ./tests

USER app

EXPOSE 8000

# curl в slim нет — healthcheck на stdlib Python.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; url = 'http://127.0.0.1:%s/healthz' % os.environ.get('PORT', '8000'); r = urllib.request.urlopen(url, timeout=3); raise SystemExit(0 if r.status == 200 else 1)"

# Shell-форма нужна, чтобы подхватить PORT, который задаёт Railway.
CMD uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
