"""What the browser asks the server about signing in.

Two questions, and the answers are hints only: every other endpoint checks
again. Hiding a button is never the permission.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from . import access, demo, entra, roles

router = APIRouter(prefix="/api/auth")


class AccessIn(BaseModel):
    code: str = ""


@router.get("/access")
def access_state(request: Request):
    """Anonymous. What a visitor needs before anything else will answer."""
    s = get_settings()
    out: dict = {
        "mode": s.auth_mode,
        "code_required": access.required() and not access.granted(request),
        "notice": s.notice or None,
    }
    if s.auth_mode == "entra":
        out["entra"] = {
            "configured": entra.configured(),
            "instance": s.entra_instance,
            "tenant_id": s.entra_tenant_id or None,
            "client_id": s.entra_client_id or None,
            "audience": entra.audience() if entra.configured() else None,
            "scope": f"{entra.audience()}/{s.entra_scope}" if entra.configured() else None,
        }
    if s.auth_mode == "demo":
        out["demo"] = {"roles": demo.options(), "switching": s.allow_identity_switching}
    return out


@router.post("/access")
def enter_code(body: AccessIn, request: Request, response: Response):
    """Check the shared code. Rate-limited, and compared in fixed time."""
    if not access.required():
        return {"ok": True}
    ok, why = access.check(body.code or "", access.client_of(request))
    if not ok:
        raise HTTPException(429 if "Too many" in (why or "") else 403,
                            {"error": "access_code_required", "message": why})
    s = get_settings()
    response.set_cookie(access.COOKIE, access.cookie_value(),
                        max_age=s.demo_access_cookie_days * 24 * 3600,
                        httponly=True, samesite="lax", secure=s.cookie_secure)
    return {"ok": True}


class RoleIn(BaseModel):
    role: str


@router.post("/demo-identity")
def pick_role(body: RoleIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Demo mode: act as one of the seeded accounts."""
    s = get_settings()
    if s.auth_mode != "demo":
        raise HTTPException(404, "Not a demo instance.")
    if access.required() and not access.granted(request):
        raise HTTPException(403, {"error": "access_code_required",
                                  "message": "Enter the access code you were given."})
    if body.role not in roles.ALL:
        raise HTTPException(422, "Choose one of the roles offered.")
    already = demo.role_from_cookie(request.cookies.get(demo.COOKIE))
    if already and not s.allow_identity_switching:
        raise HTTPException(403, "Changing role is switched off on this instance.")
    demo.seed(db)
    response.set_cookie(demo.COOKIE, demo.cookie_value(body.role), max_age=365 * 24 * 3600,
                        httponly=True, samesite="lax", secure=s.cookie_secure)
    return {"role": body.role}


@router.get("/context")
def context(request: Request, db: Session = Depends(get_db)):
    """Who is signed in, their roles, and what the interface may offer.

    Answers rather than refuses when nobody is signed in yet: the browser needs
    to know which screen to show, and that is not a secret.
    """
    from . import resolve

    s = get_settings()
    base: dict = {"mode": s.auth_mode, "notice": s.notice or None,
                  "code_required": access.required() and not access.granted(request),
                  "switching": s.allow_identity_switching if s.auth_mode == "demo" else False}
    try:
        person = resolve(request, db, request.headers.get("x-dev-user"),
                         request.headers.get("x-dev-name"))
    except HTTPException as e:
        detail = e.detail if isinstance(e.detail, dict) else {"error": "sign_in_required",
                                                              "message": str(e.detail)}
        return {**base, "signed_in": False, **detail}
    return {
        **base,
        "signed_in": True,
        "name": person.faculty.name,
        "email": person.faculty.email,
        "demo_identity": person.demo_identity,
        "roles": sorted(person.roles),
        "role_labels": [roles.CATALOGUE[r].label for r in sorted(person.roles) if r in roles.CATALOGUE],
        "can": roles.can_offer(person.roles),
    }


@router.post("/sign-out", status_code=204)
def sign_out(response: Response):
    """Forget the demo role. The access code is kept: it is not a sign-in."""
    response.delete_cookie(demo.COOKIE)


__all__ = ["router"]
