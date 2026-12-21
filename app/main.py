"""CampusFinder: application entry point."""
import logging
from urllib.parse import urlparse
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .config import settings
from .database import db
from .deps import init_services, services
from .routers import admin, auth, student
from .web import CSRFError, LoginRequired, flash, redirect, render, render_error, safe_next

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("campusfinder")
BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.bootstrap()                 # extension, tables, indexes, functions, triggers, views
    db.open()
    init_services()                # loads the CLIP model
    services.auth.ensure_admin()
    services.admin.refresh_views()
    log.info("CampusFinder is ready: http://%s:%s", settings.host, settings.port)
    yield
    db.close()


app = FastAPI(title="CampusFinder", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="cf_session",
                   max_age=settings.session_hours * 3600, same_site="lax", https_only=False)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if not request.url.path.startswith("/static"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


app.include_router(auth.router)
app.include_router(student.router)
app.include_router(admin.router)


# ---- error handling -------------------------------------------------------------------------
def _wants_json(request: Request) -> bool:
    return request.url.path.startswith("/api/")


@app.exception_handler(LoginRequired)
async def login_required_handler(request: Request, exc: LoginRequired):
    if _wants_json(request):
        return JSONResponse({"error": "Please sign in."}, status_code=401)
    flash(request, "Please sign in to continue.", "info")
    return redirect(f"/login?next={exc.next_url}")


@app.exception_handler(CSRFError)
async def csrf_handler(request: Request, exc: CSRFError):
    if _wants_json(request):
        return JSONResponse({"error": "Security check failed. Reload the page."}, status_code=403)
    flash(request, "Your session expired or the security check failed. Please try again.", "error")
    ref = urlparse(request.headers.get("referer", ""))
    target = (ref.path + (f"?{ref.query}" if ref.query else "")) if ref.path else "/"
    return redirect(safe_next(target, "/"))


@app.exception_handler(HTTPException)
async def http_handler(request: Request, exc: HTTPException):
    if _wants_json(request):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    titles = {403: "Access denied", 404: "Page not found", 405: "Action not allowed"}
    detail = exc.detail if isinstance(exc.detail, str) and exc.status_code != 404 else \
        "The page you are looking for does not exist or has been moved."
    return render(request, "error.html", status_code=exc.status_code, code=exc.status_code,
                  title=titles.get(exc.status_code, "Something went wrong"), detail=detail)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    if _wants_json(request):
        return JSONResponse({"error": "Invalid request."}, status_code=422)
    return render(request, "error.html", status_code=400, code=400, title="Invalid request",
                  detail="Some of the submitted information was not understood. Go back and try again.")


@app.exception_handler(psycopg.OperationalError)
async def db_down_handler(request: Request, exc: psycopg.OperationalError):
    log.error("Database unavailable: %s", exc)
    if _wants_json(request):
        return JSONResponse({"error": "Database unavailable."}, status_code=503)
    return render(request, "error.html", status_code=503, code=503, title="Database unavailable",
                  detail="The database is not reachable right now. Please try again in a moment.")


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    log.exception("Unhandled error on %s", request.url.path)
    if _wants_json(request):
        return JSONResponse({"error": "Unexpected server error."}, status_code=500)
    return render_error(request, 500, "Unexpected error",
                        "Something went wrong on our side. Your data is safe; please try again.")
