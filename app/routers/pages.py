"""Лендинг, healthcheck, PWA, сброс демо (раздел 6)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from ..config import BASE_DIR, local_today, settings
from ..db import SessionLocal, engine
from ..templating import templates

logger = logging.getLogger("tracker.pages")
router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def landing(request: Request):
    return templates.TemplateResponse(request, "landing.html", {"page_title": None})


@router.get("/healthz")
def healthz():
    from sqlalchemy import text

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # pragma: no cover
        logger.exception("healthcheck failed")
        return JSONResponse({"status": "error"}, status_code=503)
    return JSONResponse({"status": "ok", "date": local_today().isoformat()})


@router.get("/manifest.webmanifest")
def manifest():
    return FileResponse(
        BASE_DIR / "static" / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@router.get("/sw.js")
def service_worker():
    return FileResponse(
        BASE_DIR / "static" / "sw.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/404", response_class=HTMLResponse)
def not_found_page(request: Request):
    return templates.TemplateResponse(
        request, "404.html", {"page_title": "Страница не найдена"}, status_code=404
    )


@router.post("/admin/reset")
def admin_reset(request: Request, token: str | None = Form(default=None)):
    provided = request.headers.get("X-Demo-Token") or token or ""
    if not settings.demo_reset_token or provided != settings.demo_reset_token:
        return JSONResponse({"detail": "Неверный токен"}, status_code=403)
    from ..services.demo import reset_demo_data

    reset_demo_data(engine)
    logger.info("Демо-данные сброшены")
    if request.headers.get("accept", "").find("text/html") >= 0:
        return RedirectResponse("/today", status_code=303)
    return JSONResponse({"status": "reset", "date": local_today().isoformat()})
