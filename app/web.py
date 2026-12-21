"""Web helpers: templates, flash messages, CSRF protection and role-based access."""
import secrets
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from .database import db
from .services.item_service import STATUS_LABELS

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


# ---- template filters -----------------------------------------------------------------------
def _fmt_datetime(value) -> str:
    if not value:
        return "-"
    if isinstance(value, datetime):
        return value.astimezone().strftime("%d %b %Y, %I:%M %p")
    return value.strftime("%d %b %Y")


def _time_ago(value) -> str:
    if not isinstance(value, datetime):
        return ""
    seconds = int((datetime.now(timezone.utc) - value).total_seconds())
    if seconds < 60:
        return "just now"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return ""


def _percent(value) -> int:
    return int(round(float(value or 0) * 100))


templates.env.filters["dt"] = _fmt_datetime
templates.env.filters["ago"] = _time_ago
templates.env.filters["dshort"] = lambda d: d.strftime("%d %b") if d else ""
templates.env.filters["pct"] = _percent
templates.env.filters["status_label"] = lambda s: STATUS_LABELS.get(s, s)
templates.env.filters["first_name"] = lambda n: (n or "").split(" ")[0]
templates.env.filters["short_name"] = lambda n: (lambda p: f"{p[0]} {p[1][0]}." if len(p) > 1 else p[0])((n or "User").split())


# ---- flash messages (shown as toast pop-ups) ------------------------------------------------
def flash(request: Request, message: str, kind: str = "success") -> None:
    request.session.setdefault("_flashes", [])
    request.session["_flashes"] = request.session["_flashes"] + [{"kind": kind, "message": message}]


# ---- CSRF -----------------------------------------------------------------------------------
def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


class CSRFError(Exception):
    pass


async def csrf_protect(request: Request) -> None:
    """Dependency: every state-changing request must carry the session's CSRF token."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    expected = request.session.get("csrf")
    supplied = request.headers.get("x-csrf-token")
    if not supplied:
        form = await request.form()
        supplied = form.get("csrf_token")
    if not expected or not supplied or not secrets.compare_digest(str(supplied), expected):
        raise CSRFError()


# ---- authentication / authorisation ---------------------------------------------------------
class LoginRequired(Exception):
    def __init__(self, next_url: str = "/"):
        self.next_url = next_url


def current_user(request: Request) -> dict | None:
    if hasattr(request.state, "user"):
        return request.state.user
    user = None
    uid = request.session.get("uid")
    if uid:
        user = db.fetch_one("SELECT user_id, full_name, email, phone, role, is_active FROM users WHERE user_id = %s", (uid,))
        if not user or not user["is_active"]:
            request.session.pop("uid", None)
            user = None
    request.state.user = user
    return user


def require_user(request: Request) -> dict:
    user = current_user(request)
    if not user:
        raise LoginRequired(request.url.path if request.method == "GET" else "/")
    return user


def require_student(request: Request) -> dict:
    user = require_user(request)
    if user["role"] != "student":
        raise HTTPException(403, "This page is only available to students.")
    return user


def require_admin(request: Request) -> dict:
    user = require_user(request)
    if user["role"] != "admin":
        raise HTTPException(403, "You do not have permission to open this page.")
    return user


def safe_next(url: str | None, default: str) -> str:
    if url and url.startswith("/") and not url.startswith("//") and "\\" not in url:
        return url
    return default


def home_for(user: dict) -> str:
    return "/admin" if user["role"] == "admin" else "/dashboard"


# ---- rendering ------------------------------------------------------------------------------
def render(request: Request, name: str, status_code: int = 200, **context):
    from .deps import services  # local import avoids a circular import at start-up
    user = current_user(request)
    flashes = request.session.pop("_flashes", [])
    context.update(user=user, csrf_token=csrf_token(request), flashes=flashes,
                   path=request.url.path, today=date.today().isoformat())
    if user:
        context["unread"] = services.notifications.unread_count(user["user_id"])
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def redirect(url: str, status_code: int = 303) -> RedirectResponse:
    return RedirectResponse(url, status_code=status_code)


def paginate(total: int, page: int, per_page: int) -> dict:
    pages = max(1, -(-total // per_page))
    page = min(max(page, 1), pages)
    return {"page": page, "pages": pages, "total": total, "per_page": per_page,
            "has_prev": page > 1, "has_next": page < pages}


def render_error(request: Request, status_code: int, title: str, detail: str):
    """Error page that also works when the session middleware is not available (HTTP 500 path)."""
    try:
        return render(request, "error.html", status_code=status_code, code=status_code, title=title, detail=detail)
    except Exception:
        return templates.TemplateResponse(request, "error.html", {
            "user": None, "csrf_token": "", "flashes": [], "path": request.url.path, "today": date.today().isoformat(),
            "code": status_code, "title": title, "detail": detail}, status_code=status_code)
