"""The shared access code in front of the hosted demo.

This is not authentication and is never treated as such. It says nothing about
who the visitor is and grants no permission. It stops a public URL from being
walked into, and that is all it is for; every role rule still applies behind
it.

Three things make it worth having rather than theatre: the code is compared in
fixed time, the endpoint that checks it is rate-limited per address, and the
cookie it sets is signed so it cannot be forged. Three things keep it honest:
it is set on the host and never committed, the data behind it is synthetic,
and the server refuses to start in demo mode without it.
"""

from __future__ import annotations

import hmac
import time
from collections import defaultdict

from fastapi import Request
from itsdangerous import BadSignature, URLSafeTimedSerializer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from ..config import get_settings

COOKIE = "eduforge_access"
GRANTED = "granted"

# What works before the code is entered: the gate itself, and the health check
# the host pings. Nothing else.
OPEN_PATHS = ("/api/auth/access", "/api/health")

# Guessing a code should be slow. Per address, not global, so one visitor
# cannot lock everyone else out.
MAX_TRIES = 8
WINDOW_SECONDS = 300

_tries: dict[str, list[float]] = defaultdict(list)


def required() -> bool:
    s = get_settings()
    return s.auth_mode == "demo" and bool(s.demo_access_code)


def _serializer() -> URLSafeTimedSerializer:
    secret = get_settings().session_secret or get_settings().demo_access_code
    return URLSafeTimedSerializer(secret, salt="eduforge-access")


def granted(request: Request) -> bool:
    if not required():
        return True
    token = request.cookies.get(COOKIE)
    if not token:
        return False
    try:
        age = get_settings().demo_access_cookie_days * 24 * 3600
        return _serializer().loads(token, max_age=age) == GRANTED
    except (BadSignature, ValueError):
        return False


def cookie_value() -> str:
    return _serializer().dumps(GRANTED)


def check(code: str, client: str) -> tuple[bool, str | None]:
    """Is this the code? Returns (ok, why not).

    Compared with ``hmac.compare_digest`` so a wrong code takes the same time
    whatever is wrong with it.
    """
    now = time.time()
    recent = [t for t in _tries[client] if now - t < WINDOW_SECONDS]
    _tries[client] = recent
    if len(recent) >= MAX_TRIES:
        return False, "Too many tries. Wait a few minutes and try again."
    _tries[client].append(now)
    expected = get_settings().demo_access_code
    if not expected:
        return True, None
    if hmac.compare_digest(code.strip(), expected):
        _tries.pop(client, None)
        return True, None
    return False, "That code is not right."


def forget(client: str) -> None:
    """Used by the tests, so one case cannot exhaust another's allowance."""
    _tries.pop(client, None)


def client_of(request: Request) -> str:
    """Who is guessing, as well as we can tell.

    Behind the proxy the socket address is the host's own router, which changes
    between a handful of internal addresses and is the same for every visitor:
    keying the limit on it both scatters one person's tries across buckets and
    lumps everybody into the same ones. On the hosted prototype that made the
    limit do nothing at all.

    So the left-most ``X-Forwarded-For`` entry is used when there is one. It is
    written by the proxy in front of us but can be forged by whoever is calling,
    so this slows somebody guessing from a browser rather than somebody
    determined. The length of the code is what carries that weight.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    if first:
        return first
    return request.client.host if request.client else "unknown"


class AccessCodeGate(BaseHTTPMiddleware):
    """Refuse every API call until the code has been entered.

    The refusal carries its own error name, so the browser can tell "enter the
    access code" apart from "you are not signed in" and from "your role does
    not allow this". They are three different screens.
    """

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not required() or not path.startswith("/api") or path.startswith(OPEN_PATHS):
            return await call_next(request)
        if granted(request):
            return await call_next(request)
        return JSONResponse(
            status_code=403,
            content={"detail": {"error": "access_code_required",
                                "message": "This prototype is behind a shared access code. "
                                           "Enter the code you were given to continue."}},
        )


__all__ = ["COOKIE", "GRANTED", "AccessCodeGate", "check", "client_of", "cookie_value", "forget",
           "granted", "required"]
