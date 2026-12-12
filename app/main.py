"""Точка входа FastAPI: приложение, роуты, ошибки, статика (разделы 5–6)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import BASE_DIR, settings
from .db import SessionLocal, init_db
from .routers import calendar, categories, habits, pages, partials, stats, today
from .templating import templates

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("tracker")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.seed_on_start:
        try:
            from .services.demo import seed_if_empty

            with SessionLocal() as session:
                seed_if_empty(session)
        except Exception:  # сид не должен ронять приложение
            logger.exception("Не удалось выполнить сидирование демо-данных")
    yield


app = FastAPI(title=settings.title, lifespan=lifespan, docs_url=None, redoc_url=None)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

app.include_router(pages.router)
app.include_router(today.router)
app.include_router(habits.router)
app.include_router(categories.router)
app.include_router(calendar.router)
app.include_router(stats.router)
app.include_router(partials.router)


def _wants_html(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    return "text/html" in accept or request.headers.get("hx-request") is not None


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404 and _wants_html(request):
        return templates.TemplateResponse(
            request, "404.html", {"page_title": "Страница не найдена"}, status_code=404
        )
    if exc.status_code == 404:
        return JSONResponse({"detail": exc.detail}, status_code=404)
    if exc.status_code in (301, 302, 303, 307, 308) or isinstance(exc, RedirectResponse):
        return RedirectResponse(exc.headers.get("location", "/"), status_code=exc.status_code)
    if _wants_html(request):
        return templates.TemplateResponse(
            request,
            "error.html",
            {"page_title": "Ошибка", "status_code": exc.status_code, "detail": exc.detail},
            status_code=exc.status_code,
        )
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Некорректные данные формы"}, status_code=422)


@app.exception_handler(Exception)
async def server_error_handler(request: Request, exc: Exception):
    logger.exception("Необработанная ошибка: %s %s", request.method, request.url.path)
    if _wants_html(request):
        return templates.TemplateResponse(
            request,
            "error.html",
            {"page_title": "Что-то пошло не так", "status_code": 500, "detail": None},
            status_code=500,
        )
    return JSONResponse({"detail": "Internal Server Error"}, status_code=500)
