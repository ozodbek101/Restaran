"""Ilovaning kirish nuqtasi:  uvicorn app.main:app --host 0.0.0.0 --port 8000"""
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from .backup import backup_loop
from .config import settings
from .db import engine
from .routes import admin, auth, dashboard, entries, movements, reports
from .seed import init_db
from .web import LoginRequired, PasswordChangeRequired, csrf_protect, render

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ombor")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    task = asyncio.create_task(backup_loop()) if (settings.auto_backup and settings.is_sqlite) else None
    try:
        yield
    finally:
        if task:
            task.cancel()
        engine.dispose()


app = FastAPI(
    title=settings.app_name, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
    dependencies=[Depends(csrf_protect)],
)
app.add_middleware(
    SessionMiddleware, secret_key=settings.secret_key, session_cookie="ombor_session",
    max_age=settings.session_hours * 3600, same_site="lax", https_only=settings.cookie_secure,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if not request.url.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
for module in (auth, dashboard, entries, movements, reports, admin):
    app.include_router(module.router)


@app.get("/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return JSONResponse({"ok": True})


ERROR_TEXT = {
    400: "So'rov noto'g'ri.",
    403: "Bu sahifaga kirish huquqingiz yo'q.",
    404: "Sahifa topilmadi.",
    405: "Bu amal ruxsat etilmagan.",
}


@app.exception_handler(LoginRequired)
async def _login_required(request: Request, _exc):
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if request.method != "GET":
        target = "/"
    return RedirectResponse(f"/login?next={quote(target)}", status_code=303)


@app.exception_handler(PasswordChangeRequired)
async def _password_required(request: Request, _exc):
    return RedirectResponse("/account/password", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException):
    message = exc.detail if isinstance(exc.detail, str) and exc.detail and exc.detail not in (
        "Not Found", "Forbidden", "Method Not Allowed", "Bad Request") else ERROR_TEXT.get(exc.status_code, "Xatolik.")
    return render(request, "error.html", status_code=exc.status_code, code=exc.status_code, message=message)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, _exc):
    return render(request, "error.html", status_code=400, code=400, message=ERROR_TEXT[400])


@app.exception_handler(Exception)
async def _server_error(request: Request, exc: Exception):
    log.exception("Kutilmagan xato: %s %s", request.method, request.url.path)
    return HTMLResponse(
        "<!DOCTYPE html><meta charset='utf-8'><title>Xatolik</title>"
        "<body style='font-family:system-ui;padding:40px'><h1>Serverda xatolik yuz berdi</h1>"
        "<p>Ma'lumotlaringiz saqlangan. Sahifani yangilang yoki <a href='/'>bosh sahifaga</a> qayting.</p>",
        status_code=500,
    )
