"""Hardening (plan H.1 SSO, H.3 security)."""

from __future__ import annotations

import io
import time
import zipfile

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import get_settings
from app.upload_guard import RejectedUpload, check_office_zip
from tests.synth.render import to_docx
from tests.synth.specs import CSCI372, build
from tests.test_api_workflow import A


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in entries.items():
            z.writestr(n, d)
    return buf.getvalue()


def test_upload_guard():
    check_office_zip(to_docx(build(CSCI372)))  # a normal DOCX passes
    with pytest.raises(RejectedUpload, match="Macro"):
        check_office_zip(_zip({"[Content_Types].xml": b"<Types/>", "word/vbaProject.bin": b"x"}))
    with pytest.raises(RejectedUpload, match="Macro"):
        check_office_zip(_zip({"[Content_Types].xml": b"application/vnd.ms-word.document.macroEnabled.main+xml"}))
    with pytest.raises(RejectedUpload, match="bomb"):
        check_office_zip(_zip({"[Content_Types].xml": b"<Types/>", "word/document.xml": b"0" * (60 * 1024 * 1024)}))
    with pytest.raises(RejectedUpload, match="valid"):
        check_office_zip(b"PK\x03\x04 not really a zip")


def test_macro_docx_rejected_at_upload(env):
    client, _ = env
    bad = _zip({"[Content_Types].xml": b"<Types/>", "word/vbaProject.bin": b"x"})
    r = client.post("/api/syllabi", headers=A, files={"file": ("syllabus.docx", bad, "application/octet-stream")})
    assert r.status_code == 415 and "Macro" in r.text


def test_audit_log_records_security_events(env):
    client, _ = env
    from tests.test_api_workflow import upload

    v = upload(client, CSCI372, "pdf")
    client.post(f"/api/course-versions/{v['id']}/lock", headers=A)
    client.get(f"/api/course-versions/{v['id']}/source", headers=A)
    actions = [e["action"] for e in client.get("/api/audit", headers=A).json()]
    assert {"syllabus_upload", "lock", "source_download"} <= set(actions)


# ---- Entra ID against a fake tenant --------------------------------------- #
#
# No app registration exists yet, so the tenant is a local RSA key and a JWKS
# this process makes up. What is being tested is our half: that a token signed
# by the right tenant but meant for something else, or expired, or without the
# scope, or without a role, is refused -- and that a good one is believed.

TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
ISSUER = f"https://login.microsoftonline.com/{TENANT}/v2.0"
AUDIENCE = f"api://{CLIENT}"


class _FakeTenant:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def jwk(self):
        return {**jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True),
                "kid": "k1", "use": "sig", "alg": "RS256"}

    def token(self, **over):
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "subject-1", "oid": "object-1",
                  "tid": TENANT, "scp": "access_as_user", "roles": ["Faculty"],
                  "preferred_username": "dr.someone@aurak.ac.ae", "name": "Dr Someone",
                  "email": "dr.someone@aurak.ac.ae", "iat": now, "nbf": now - 10, "exp": now + 300}
        claims.update(over)
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": "k1"})


@pytest.fixture()
def entra(env, monkeypatch):
    from app.auth import entra as entra_mod

    client, _ = env
    s = get_settings()
    for k, v in {"auth_mode": "entra", "entra_tenant_id": TENANT, "entra_client_id": CLIENT,
                 "entra_audience": "", "entra_scope": "access_as_user"}.items():
        monkeypatch.setattr(s, k, v)
    tenant = _FakeTenant()

    class _Jwks:
        def get_signing_key_from_jwt(self, token):
            return jwt.PyJWK(tenant.jwk())

    monkeypatch.setattr(entra_mod, "_jwks_client", lambda uri: _Jwks())
    return client, tenant


def _as(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_a_good_token_signs_somebody_in_and_makes_their_row(entra):

    client, tenant = entra
    assert client.get("/api/me").status_code == 401            # no token at all
    assert client.get("/api/me", headers=A).status_code == 401  # the dev header no longer works

    me = client.get("/api/me", headers=_as(tenant.token()))
    assert me.status_code == 200, me.text
    assert me.json()["email"] == "dr.someone@aurak.ac.ae"

    ctx = client.get("/api/auth/context", headers=_as(tenant.token())).json()
    assert ctx["signed_in"] is True and ctx["roles"] == ["Faculty"]
    assert ctx["can"]["questions"] is True and ctx["can"]["metrics"] is False
    assert ctx["demo_identity"] is False


def test_a_token_meant_for_something_else_is_refused(entra):
    client, tenant = entra
    for bad in (
        {"aud": "api://some-other-app"},          # another application's token
        {"iss": "https://login.microsoftonline.com/other/v2.0"},
        {"tid": "99999999-9999-9999-9999-999999999999"},
        {"exp": int(time.time()) - 60},           # expired
        {"nbf": int(time.time()) + 600},          # not yet valid
        {"scp": "something.else"},                # minted for another API
        {"scp": None},                            # no scope at all
    ):
        r = client.get("/api/me", headers=_as(tenant.token(**bad)))
        assert r.status_code == 401, f"{bad} should be refused, got {r.status_code}"
        # The same wording every time: probing tells a caller nothing.
        assert r.json()["detail"] == "Your sign-in could not be verified. Sign in again."

    assert client.get("/api/me", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_signed_in_with_no_role_can_see_nothing_and_is_told_why(entra):
    client, tenant = entra
    token = tenant.token(roles=[])

    ctx = client.get("/api/auth/context", headers=_as(token)).json()
    assert ctx["signed_in"] is True and ctx["roles"] == []
    assert all(v is False for v in ctx["can"].values())

    for path in ("/api/course-versions", "/api/team/metrics", "/api/programs"):
        r = client.get(path, headers=_as(token))
        assert r.status_code == 403, path
        assert r.json()["detail"]["error"] == "no_role"
        assert "Ask IT to assign you a role" in r.json()["detail"]["message"]

    # The sign-in endpoints still answer, or there would be no way back.
    assert client.get("/api/auth/access").status_code == 200


def test_roles_come_from_the_token_and_not_from_us(entra):
    client, tenant = entra

    teacher = _as(tenant.token(roles=["Faculty"]))
    assert client.get("/api/team/metrics", headers=teacher).status_code == 403
    assert client.get("/api/course-versions", headers=teacher).status_code == 200

    team = _as(tenant.token(roles=["ProjectTeam"]))
    assert client.get("/api/team/metrics", headers=team).status_code == 200
    assert client.get("/api/course-versions", headers=team).status_code == 200

    coordinator = _as(tenant.token(roles=["ProgramCoordinator"]))
    assert client.get("/api/programs", headers=coordinator).status_code == 403  # teacher route
    assert client.get("/api/qa/programs", headers=coordinator).status_code == 200
    for blocked in ("/api/course-versions", "/api/team/metrics"):
        assert client.get(blocked, headers=coordinator).status_code == 403

    # A role we do not know about grants nothing.
    assert client.get("/api/course-versions",
                      headers=_as(tenant.token(roles=["GlobalAdministrator"]))).status_code == 403


def test_what_the_browser_is_told_about_the_registration(entra):
    client, _ = entra
    state = client.get("/api/auth/access").json()
    assert state["mode"] == "entra"
    assert state["entra"]["configured"] is True
    assert state["entra"]["tenant_id"] == TENANT and state["entra"]["client_id"] == CLIENT
    assert state["entra"]["scope"] == f"{AUDIENCE}/access_as_user"
    assert "secret" not in str(state).lower()
