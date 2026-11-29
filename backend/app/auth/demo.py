"""The hosted demo: pick a role, no password.

Until IT issues an app registration there is no real sign-in, and a prototype
nobody can open is a prototype nobody reviews. So the demo seeds one account
per role and lets a visitor say which they are acting as.

What makes that defensible rather than sloppy: the hosted instance carries
invented data only, and every permission is enforced in the API rather than by
hiding a button, so the role rules are real and testable even though the
identity is not. Every audit event records that the actor was a demo identity.
"""

from __future__ import annotations

from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Faculty
from . import roles

COOKIE = "eduforge_identity"

# One account per role, so the tool can be seen from every side.
ACCOUNTS = [
    # The address the demo data belongs to. `scripts/seed_demo.py` and
    # `scripts/rebuild_demo.py` have always written courses as this account, so
    # a teacher who picks this role opens the demo rather than an empty tool.
    {"role": roles.FACULTY, "email": "demo.faculty@prototype.eduforge", "name": "Demo Faculty"},
    {"role": roles.PROGRAM_COORDINATOR, "email": "demo.coordinator@prototype.eduforge",
     "name": "Demo Coordinator"},
    {"role": roles.PROJECT_TEAM, "email": "demo.team@prototype.eduforge", "name": "Demo Project Team"},
]
BY_ROLE = {a["role"]: a for a in ACCOUNTS}


def _serializer() -> URLSafeTimedSerializer:
    s = get_settings()
    return URLSafeTimedSerializer(s.session_secret or s.demo_access_code or "eduforge-demo",
                                  salt="eduforge-identity")


def seed(db: Session) -> list[Faculty]:
    """Make sure the three demo accounts exist. Safe to run again."""
    out = []
    for account in ACCOUNTS:
        me = db.scalar(select(Faculty).where(Faculty.email == account["email"]))
        if me is None:
            me = Faculty(email=account["email"], name=account["name"], demo_role=account["role"])
            db.add(me)
            try:
                db.commit()
            except IntegrityError:  # two requests at once on a cold start
                db.rollback()
                me = db.scalar(select(Faculty).where(Faculty.email == account["email"]))
        elif me.demo_role != account["role"]:
            me.demo_role = account["role"]
            db.commit()
        if me is not None:
            out.append(me)
    return out


def options() -> list[dict]:
    """The cards the sign-in screen shows."""
    return [{"role": a["role"], "name": a["name"],
             "label": roles.CATALOGUE[a["role"]].label,
             "description": roles.CATALOGUE[a["role"]].description} for a in ACCOUNTS]


def cookie_value(role: str) -> str:
    return _serializer().dumps(role)


def role_from_cookie(token: str | None) -> str | None:
    if not token:
        return None
    try:
        role = _serializer().loads(token, max_age=365 * 24 * 3600)
    except (BadSignature, ValueError):
        return None
    return role if role in roles.ALL else None


def resolve(db: Session, token: str | None) -> tuple[Faculty, frozenset[str]] | None:
    """Who is acting, from the identity cookie or from DEMO_AUTO_USER.

    Returns None when nobody has picked a role yet, which is the signal to show
    the picker rather than an error.
    """
    seed(db)
    role = role_from_cookie(token) or (get_settings().demo_auto_user or None)
    if role not in roles.ALL:
        return None
    account = BY_ROLE[role]
    me = db.scalar(select(Faculty).where(Faculty.email == account["email"]))
    if me is None:
        return None
    return me, frozenset({role})


__all__ = ["ACCOUNTS", "BY_ROLE", "COOKIE", "cookie_value", "options", "resolve",
           "role_from_cookie", "seed"]
