"""Login, logout, password and user pages, and the check that keeps everything else behind them."""

import time
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse, Response
from loguru import logger

from accounts import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, SESSION_LENGTH, AccountError
from pages import templates

COOKIE = "hl7_session"
MAX_ATTEMPTS = 5
ATTEMPT_WINDOW = 15 * 60  # seconds

router = APIRouter()
Text = Annotated[str, Form()]


class LoginAttempts:
    """Slows down password guessing by limiting attempts per address and username."""

    def __init__(self):
        self.attempts: dict[tuple[str, str], list[float]] = {}

    def allow(self, key: tuple[str, str]) -> bool:
        """Counts the attempt before the password is checked, so parallel requests can't get around the limit."""
        since = time.monotonic() - ATTEMPT_WINDOW
        self.attempts = {k: recent for k, times in self.attempts.items() if (recent := [t for t in times if t > since])}
        times = self.attempts.setdefault(key, [])
        if len(times) >= MAX_ATTEMPTS:
            return False
        times.append(time.monotonic())
        return True

    def clear(self, key: tuple[str, str]) -> None:
        self.attempts.pop(key, None)


async def require_login(request: Request, call_next) -> Response:
    """Middleware. Every path needs a login unless it is listed here, so new pages are protected automatically."""
    path = request.url.path
    if path.startswith("/static/"):
        return await call_next(request)

    # Browsers send Origin with every form post. This stops other sites from posting forms as the logged-in user.
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "Request came from another site."}, 403)

    token = request.cookies.get(COOKIE)
    user = await run_in_threadpool(request.app.state.accounts.session_user, token) if token else None
    request.state.user = user

    if path != "/login" and user is None:
        response = _refuse(path, 401, "Not logged in.", "/login")
    elif user and user.must_change_password and path not in ("/login", "/password", "/logout"):
        response = _refuse(path, 403, "Change your password first.", "/password")
    else:
        response = await call_next(request)
    # Pages contain patient details, so keep them out of the browser's cache and out of other sites' frames.
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def _refuse(path: str, status: int, detail: str, page: str) -> Response:
    if path.startswith("/api/"):
        return JSONResponse({"detail": detail}, status)
    return RedirectResponse(page, 303)


def _log_in(request: Request, username: str) -> Response:
    response = RedirectResponse("/", 303)
    response.set_cookie(
        COOKIE,
        request.app.state.accounts.start_session(username),
        max_age=int(SESSION_LENGTH.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return response


@router.get("/login")
def login_page(request: Request):
    if request.state.user:
        return RedirectResponse("/", 303)
    return templates.TemplateResponse(request, "login.html")


@router.post("/login")
def login(request: Request, username: Text = "", password: Text = ""):
    accounts, attempts = request.app.state.accounts, request.app.state.login_attempts
    address = request.client.host if request.client else "unknown"
    username = username.strip().lower()
    key = (address, username)

    if not attempts.allow(key):
        error, status = "Too many attempts. Try again in 15 minutes.", 429
    elif not accounts.check_password(username, password):
        error, status = "The username or password is not correct.", 401
    else:
        attempts.clear(key)
        logger.info("{} logged in from {}", username, address)
        return _log_in(request, username)

    # Someone may type their password in the username box, so only log names that exist.
    known = any(user.username == username for user in accounts.users())
    logger.warning("Failed login for {} from {}", username if known else "an unknown user", address)
    return templates.TemplateResponse(request, "login.html", {"error": error, "username": username}, status)


@router.post("/logout")
def logout(request: Request):
    request.app.state.accounts.end_session(request.cookies[COOKIE])
    logger.info("{} logged out", request.state.user.username)
    response = RedirectResponse("/login", 303)
    response.delete_cookie(COOKIE)
    return response


def _password_page(request: Request, error: str = "", status: int = 200):
    limits = {"min_length": MIN_PASSWORD_LENGTH, "max_length": MAX_PASSWORD_LENGTH}
    return templates.TemplateResponse(request, "password.html", {"error": error} | limits, status)


@router.get("/password")
def password_page(request: Request):
    return _password_page(request)


@router.post("/password")
def change_password(request: Request, current: Text = "", new: Text = "", repeated: Text = ""):
    username = request.state.user.username
    try:
        request.app.state.accounts.change_password(username, current, new, repeated)
    except AccountError as e:
        return _password_page(request, str(e), 400)
    logger.info("{} changed their password", username)
    return _log_in(request, username)


def _users_page(request: Request, status: int = 200, **values):
    values["users"] = request.app.state.accounts.users()
    return templates.TemplateResponse(request, "users.html", values, status)


def _require_admin(request: Request) -> None:
    if not request.state.user.is_admin:
        raise HTTPException(403, "Only administrators can manage users.")


@router.get("/users")
def users_page(request: Request):
    _require_admin(request)
    return _users_page(request)


@router.post("/users")
def manage_users(
    request: Request,
    action: Annotated[Literal["create", "reset", "remove"], Form()] = "create",
    username: Text = "",
    is_admin: Annotated[bool, Form()] = False,
):
    _require_admin(request)
    accounts, admin = request.app.state.accounts, request.state.user.username
    username = username.strip().lower()
    password = None
    try:
        if action == "create":
            password = accounts.create_user(username, is_admin)
            logger.info("{} created user {}", admin, username)
        elif action == "reset":
            if username == admin:
                raise AccountError("Use the Password page to change your own password.")
            password = accounts.reset_password(username)
            logger.info("{} reset the password of {}", admin, username)
        else:
            accounts.remove_user(username, admin)
            logger.info("{} removed user {}", admin, username)
    except AccountError as e:
        # Keep what was typed in the form, but don't fill it in when a button in the list was used.
        typed = username if action == "create" else ""
        return _users_page(request, 400, error=str(e), username=typed)
    return _users_page(request, done=action, name=username, password=password)
