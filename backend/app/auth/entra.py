"""Microsoft Entra ID: the browser signs in, the API validates a token.

The browser does the authorization-code flow with PKCE and holds no secret.
What reaches us is an access token in an ``Authorization: Bearer`` header, and
this module's only job is to decide whether to believe it.

Everything is checked, not just the signature: a token signed by the right
tenant but meant for a different application is still somebody else's token.

Roles come from the token's ``roles`` claim and never from our database.
Granting a role is IT's act. A signed-in person with no role is signed in and
can see nothing, which is the honest result for the thousands of accounts in a
tenant who do not teach.
"""

from __future__ import annotations

import time
from typing import Any

import jwt
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Faculty
from . import roles as role_names

_jwks_cache: dict[str, tuple[float, Any]] = {}
JWKS_TTL = 3600


def configured() -> bool:
    s = get_settings()
    return bool(s.entra_tenant_id and s.entra_client_id)


def authority() -> str:
    s = get_settings()
    return f"{s.entra_instance.rstrip('/')}/{s.entra_tenant_id}"


def issuer() -> str:
    return f"{authority()}/v2.0"


def audience() -> str:
    s = get_settings()
    return s.entra_audience or f"api://{s.entra_client_id}"


def jwks_uri() -> str:
    return f"{authority()}/discovery/v2.0/keys"


def _jwks_client(uri: str) -> jwt.PyJWKClient:
    hit = _jwks_cache.get(uri)
    if hit and time.time() - hit[0] < JWKS_TTL:
        return hit[1]
    client = jwt.PyJWKClient(uri)
    _jwks_cache[uri] = (time.time(), client)
    return client


def _refuse(message: str) -> HTTPException:
    # The same wording whatever was wrong with the token: a caller probing for
    # which check failed learns nothing from it.
    return HTTPException(401, message)


def claims_from(token: str) -> dict:
    """Validate the token and return its claims, or raise 401."""
    if not configured():
        raise HTTPException(500, "Sign-in is not set up: ENTRA_TENANT_ID and ENTRA_CLIENT_ID are missing.")
    s = get_settings()
    try:
        key = _jwks_client(jwks_uri()).get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token, key,
            algorithms=["RS256", "PS256", "ES256"],
            audience=audience(),
            issuer=issuer(),
            options={"require": ["exp", "nbf", "aud", "iss", "sub"], "verify_nbf": True},
        )
    except jwt.PyJWTError as e:
        raise _refuse("Your sign-in could not be verified. Sign in again.") from e

    if claims.get("tid") != s.entra_tenant_id:
        raise _refuse("Your sign-in could not be verified. Sign in again.")

    # The scope the browser was granted. Without it the token was minted for
    # something other than this API.
    scopes = str(claims.get("scp") or "").split()
    if s.entra_scope not in scopes:
        raise _refuse("Your sign-in could not be verified. Sign in again.")
    return claims


def roles_in(claims: dict) -> frozenset[str]:
    """The app roles IT assigned, and nothing we invented."""
    raw = claims.get("roles") or []
    if isinstance(raw, str):
        raw = [raw]
    return frozenset(r for r in raw if r in role_names.ALL)


def person(db: Session, claims: dict) -> Faculty:
    """Find or make the row that owns this person's work.

    Keyed by the object id, which Entra keeps stable even when somebody's name
    or address changes. The row holds no role.
    """
    oid = str(claims.get("oid") or claims.get("sub") or "").strip()
    if not oid:
        raise _refuse("Your sign-in could not be verified. Sign in again.")
    upn = claims.get("preferred_username") or claims.get("upn") or ""
    email = (claims.get("email") or upn or f"{oid}@entra.local").strip().lower()
    name = (claims.get("name") or upn or email.split("@")[0]).strip()[:200]

    me = db.scalar(select(Faculty).where(Faculty.entra_oid == oid))
    if me is None:
        # Somebody who used an earlier mode, matched by address this once and
        # then keyed by object id from here on.
        me = db.scalar(select(Faculty).where(Faculty.email == email))
    if me is None:
        me = Faculty(email=email, name=name, entra_oid=oid, upn=upn or None)
        db.add(me)
        try:
            db.commit()
        except IntegrityError:  # first sign-in fires several requests at once
            db.rollback()
            me = db.scalar(select(Faculty).where(Faculty.entra_oid == oid))
            if me is None:
                raise _refuse("Your sign-in could not be verified. Sign in again.") from None
        return me

    changed = False
    for field, value in (("entra_oid", oid), ("upn", upn or None), ("name", name)):
        if value and getattr(me, field) != value:
            setattr(me, field, value)
            changed = True
    if changed:
        db.commit()
    return me


__all__ = ["audience", "authority", "claims_from", "configured", "issuer", "jwks_uri", "person",
           "roles_in"]
