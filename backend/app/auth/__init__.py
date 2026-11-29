"""Who is using the tool, and what they may do.

Everything about identity lives in this package, behind one interface the rest
of the application uses: ``current_person`` for whoever is signed in, and the
dependencies built on it for what each role may reach. Nothing outside knows
which mode is running.

That is the point of the arrangement rather than tidiness. IT described their
registration with "Entity Identifier" and "Reply URL", which is SAML wording
while this is written for OpenID Connect. If they answer SAML, only this
package changes.

Three modes:

* ``demo``   the hosted prototype. A shared access code in front of it, then a
             visitor picks which role they are acting as. No password,
             invented data, every permission still checked here.
* ``entra``  Microsoft Entra ID. The browser signs in and the API validates
             the access token; roles come from the token.
* ``dev``    the X-Dev-User header, for local development and tests. Refused
             unless ``APP_ENV=development``, so it can never be what a hosted
             instance falls back to.
"""

from __future__ import annotations

import re

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Faculty
from . import access, demo, entra, roles
from .roles import FACULTY, PROGRAM_COORDINATOR, PROJECT_TEAM

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Person:
    """Whoever is signed in, and what they are allowed to be."""

    def __init__(self, faculty: Faculty, roles_: frozenset[str], demo_identity: bool = False) -> None:
        self.faculty = faculty
        self.roles = roles_
        self.demo_identity = demo_identity


# --------------------------------------------------------------------------- #
# Starting up
# --------------------------------------------------------------------------- #

def check_startup() -> None:
    """Refuse to start rather than start open.

    A misconfigured instance that runs anyway is worse than one that will not:
    the first is a public URL nobody meant to publish, the second is a log line
    saying which variable to set.
    """
    s = get_settings()
    mode = s.auth_mode
    if mode not in {"demo", "entra", "dev"}:
        raise RuntimeError(f"AUTH_MODE must be demo, entra or dev; it is '{mode}'.")
    development = s.app_env == "development"
    if mode == "dev" and not development:
        raise RuntimeError("AUTH_MODE=dev trusts a header and is for local development only. "
                           "Set APP_ENV=development, or choose demo or entra.")
    if mode == "demo" and not development and not s.demo_access_code:
        raise RuntimeError("AUTH_MODE=demo on a hosted instance needs a shared access code. "
                           "Set DEMO_ACCESS_CODE, or set APP_ENV=development for local use.")
    if mode == "entra" and not entra.configured():
        missing = [n for n, v in (("ENTRA_TENANT_ID", s.entra_tenant_id),
                                  ("ENTRA_CLIENT_ID", s.entra_client_id)) if not v]
        raise RuntimeError("AUTH_MODE=entra needs the app registration IT issues. "
                           f"Set {' and '.join(missing)}.")
    if mode == "demo" and s.demo_auto_user and not development:
        raise RuntimeError("DEMO_AUTO_USER skips the sign-in screen and is for local use only. "
                           "Unset it, or set APP_ENV=development.")


# --------------------------------------------------------------------------- #
# Who is signed in
# --------------------------------------------------------------------------- #

def _get_or_create(db: Session, email: str, name: str | None) -> Faculty:
    email = email.strip().lower()
    me = db.scalar(select(Faculty).where(Faculty.email == email))
    if me is None:
        me = Faculty(email=email, name=(name or email.split("@")[0]).strip()[:200])
        db.add(me)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            me = db.scalar(select(Faculty).where(Faculty.email == email))
            assert me is not None
            return me
    elif name and me.name != name.strip()[:200]:
        me.name = name.strip()[:200]
        db.commit()
    return me


def resolve(request: Request, db: Session, x_dev_user: str | None, x_dev_name: str | None) -> Person:
    s = get_settings()
    mode = s.auth_mode

    if mode == "demo":
        if access.required() and not access.granted(request):
            raise HTTPException(403, {"error": "access_code_required",
                                      "message": "Enter the access code you were given."})
        found = demo.resolve(db, request.cookies.get(demo.COOKIE))
        if found is None:
            raise HTTPException(401, {"error": "pick_a_role",
                                      "message": "Choose which role you are looking at this as."})
        person, role_set = found
        return Person(person, role_set, demo_identity=True)

    if mode == "entra":
        header = request.headers.get("authorization") or ""
        if not header.lower().startswith("bearer "):
            raise HTTPException(401, {"error": "sign_in_required",
                                      "message": "Sign in with your AURAK account."})
        claims = entra.claims_from(header.split(" ", 1)[1].strip())
        return Person(entra.person(db, claims), entra.roles_in(claims))

    # dev: already refused at startup outside development.
    if not x_dev_user or not _EMAIL.match(x_dev_user.strip()):
        raise HTTPException(401, "Sign in first (dev mode: send X-Dev-User: <email>).")
    me = _get_or_create(db, x_dev_user, x_dev_name)
    # Teacher unless the request asks for something else, so a developer can
    # try every role without an identity provider: X-Dev-Roles: ProjectTeam.
    asked = [r.strip() for r in (request.headers.get("x-dev-roles") or "").split(",") if r.strip()]
    granted = frozenset(r for r in asked if r in roles.ALL) or frozenset({FACULTY})
    return Person(me, granted)


def current_person(
    request: Request,
    db: Session = Depends(get_db),
    x_dev_user: str | None = Header(default=None),
    x_dev_name: str | None = Header(default=None),
    x_dev_roles: str | None = Header(default=None),
) -> Person:
    """Whoever is signed in, with their roles. No permission implied."""
    return resolve(request, db, x_dev_user, x_dev_name)


def _needs(person: Person, allowed: bool, message: str) -> Faculty:
    if not person.roles:
        raise HTTPException(403, {"error": "no_role",
                                  "message": "You are signed in, but you do not have access to "
                                             "EduForge yet. Ask IT to assign you a role."})
    if not allowed:
        raise HTTPException(403, message)
    return person.faculty


def current_faculty(person: Person = Depends(current_person)) -> Faculty:
    """Somebody who may open courses, questions, quizzes and marking."""
    return _needs(person, roles.teaches(person.roles),
                  "This is a read-only program coordinator account; it can't open courses, "
                  "questions or marks.")


def current_viewer(person: Person = Depends(current_person)) -> Faculty:
    """A read-only program coordinator, and nobody else."""
    return _needs(person, roles.coordinator_only(person.roles),
                  "Program coordinator accounts only.")


def current_person_or_viewer(person: Person = Depends(current_person)) -> Faculty:
    """Anyone who may see program coverage, teacher or coordinator."""
    return _needs(person, roles.reads_coverage(person.roles),
                  "You do not have access to program coverage.")


def current_team(person: Person = Depends(current_person)) -> Faculty:
    """The project team, for the metrics page."""
    return _needs(person, roles.sees_metrics(person.roles),
                  "The metrics page is for the project team.")


def is_viewer(person: Faculty) -> bool:
    """Kept for the few callers that ask about a Faculty row rather than the
    request. True only for a seeded demo coordinator."""
    return person.demo_role == PROGRAM_COORDINATOR


from .routes import router

__all__ = ["FACULTY", "PROGRAM_COORDINATOR", "PROJECT_TEAM", "Person", "access", "check_startup",
           "current_faculty", "current_person", "current_person_or_viewer", "current_team",
           "current_viewer", "demo", "entra", "is_viewer", "resolve", "roles", "router"]
