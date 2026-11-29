"""The shared access code, the startup refusals, and the demo role picker.

The access code is not authentication and is never treated as such: it says
nothing about who the visitor is and grants nothing. These tests hold it to
what it does claim -- that a public URL cannot be walked into, that guessing is
slow, and that the cookie cannot be forged.
"""

from __future__ import annotations

import inspect
import time

import pytest

from app.auth import access, check_startup
from app.config import get_settings

CODE = "open-sesame-2026"


@pytest.fixture()
def gated(env, monkeypatch):
    client, _ = env
    s = get_settings()
    monkeypatch.setattr(s, "auth_mode", "demo")
    monkeypatch.setattr(s, "demo_access_code", CODE)
    monkeypatch.setattr(s, "session_secret", "s" * 40)
    access.forget("testclient")
    yield client
    access.forget("testclient")


# --------------------------------------------------------------------------- #
# Refusing to start, rather than starting open
# --------------------------------------------------------------------------- #

def test_a_hosted_demo_without_a_code_refuses_to_start(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "app_env", "production")
    monkeypatch.setattr(s, "auth_mode", "demo")
    monkeypatch.setattr(s, "demo_access_code", "")
    with pytest.raises(RuntimeError) as e:
        check_startup()
    assert "DEMO_ACCESS_CODE" in str(e.value)

    monkeypatch.setattr(s, "demo_access_code", CODE)
    check_startup()  # with the code, it starts


def test_entra_without_a_registration_refuses_to_start(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "app_env", "production")
    monkeypatch.setattr(s, "auth_mode", "entra")
    monkeypatch.setattr(s, "entra_tenant_id", "")
    monkeypatch.setattr(s, "entra_client_id", "")
    with pytest.raises(RuntimeError) as e:
        check_startup()
    assert "ENTRA_TENANT_ID" in str(e.value) and "ENTRA_CLIENT_ID" in str(e.value)

    monkeypatch.setattr(s, "entra_tenant_id", "t")
    with pytest.raises(RuntimeError) as e:
        check_startup()
    assert "ENTRA_CLIENT_ID" in str(e.value) and "ENTRA_TENANT_ID" not in str(e.value)

    monkeypatch.setattr(s, "entra_client_id", "c")
    check_startup()


def test_the_header_sign_in_is_refused_outside_development(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "auth_mode", "dev")
    monkeypatch.setattr(s, "app_env", "production")
    with pytest.raises(RuntimeError) as e:
        check_startup()
    assert "local development only" in str(e.value)

    monkeypatch.setattr(s, "app_env", "development")
    check_startup()


def test_skipping_the_sign_in_screen_is_refused_on_a_hosted_instance(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "app_env", "production")
    monkeypatch.setattr(s, "auth_mode", "demo")
    monkeypatch.setattr(s, "demo_access_code", CODE)
    monkeypatch.setattr(s, "demo_auto_user", "Faculty")
    with pytest.raises(RuntimeError) as e:
        check_startup()
    assert "DEMO_AUTO_USER" in str(e.value)


def test_an_unknown_mode_refuses_to_start(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_mode", "open")
    with pytest.raises(RuntimeError) as e:
        check_startup()
    assert "demo, entra or dev" in str(e.value)


# --------------------------------------------------------------------------- #
# The gate itself
# --------------------------------------------------------------------------- #

def test_nothing_answers_until_the_code_is_entered(gated):
    client = gated
    r = client.get("/api/course-versions")
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "access_code_required"

    # Only the gate and the health check are open.
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/auth/access").json()["code_required"] is True

    assert client.post("/api/auth/access", json={"code": "wrong"}).status_code == 403
    assert client.get("/api/course-versions").status_code == 403

    assert client.post("/api/auth/access", json={"code": CODE}).status_code == 200
    assert client.get("/api/auth/access").json()["code_required"] is False
    # Past the gate, but still nobody: a code is not a sign-in.
    assert client.get("/api/me").status_code == 401
    client.post("/api/auth/demo-identity", json={"role": "Faculty"})
    assert client.get("/api/me").status_code == 200


def test_a_forged_cookie_does_not_open_the_gate(gated):
    client = gated
    client.cookies.set(access.COOKIE, "granted")
    assert client.get("/api/course-versions").status_code == 403
    client.cookies.set(access.COOKIE, "nonsense.signature")
    assert client.get("/api/course-versions").status_code == 403


def test_the_cookie_stops_working_when_it_is_old(gated):
    """A code entered last month should not still be letting somebody in."""
    import itsdangerous.timed

    client = gated
    client.post("/api/auth/access", json={"code": CODE})
    assert client.get("/api/auth/access").json()["code_required"] is False

    # Mint the same cookie as it would have been a month ago. The clock has to
    # be put back only while it is signed: itsdangerous asks the same method
    # for "now" when it checks the age, so leaving it moved would make the
    # stale cookie look fresh.
    long_ago = int(time.time()) - 30 * 24 * 3600
    signer = itsdangerous.timed.TimestampSigner
    original = signer.get_timestamp
    signer.get_timestamp = lambda self: long_ago  # type: ignore[method-assign]
    try:
        stale = access.cookie_value()
    finally:
        signer.get_timestamp = original  # type: ignore[method-assign]

    client.cookies.clear()
    sent = {"Cookie": f"{access.COOKIE}={stale}"}
    assert client.get("/api/auth/access", headers=sent).json()["code_required"] is True
    assert client.get("/api/course-versions", headers=sent).status_code == 403


def test_guessing_is_slowed_down(gated):
    client = gated
    codes = [client.post("/api/auth/access", json={"code": f"guess-{i}"}).status_code
             for i in range(access.MAX_TRIES + 2)]
    assert codes[0] == 403
    assert codes[-1] == 429
    # The limit is per address, and the right code still works once it clears.
    access.forget("testclient")
    assert client.post("/api/auth/access", json={"code": CODE}).status_code == 200


def test_one_persons_guesses_do_not_use_up_anothers(gated):
    """Behind the proxy every request arrives from the host's own router, so a
    limit keyed on the socket address counts the whole world as one visitor and
    scatters one visitor over several buckets. The forwarded address is used
    instead."""
    client = gated
    them = {"X-Forwarded-For": "203.0.113.9"}
    for _ in range(access.MAX_TRIES + 2):
        client.post("/api/auth/access", json={"code": "guess"}, headers=them)
    assert client.post("/api/auth/access", json={"code": CODE},
                       headers=them).status_code == 429

    # Somebody else, on the same router, is unaffected.
    us = {"X-Forwarded-For": "198.51.100.4"}
    assert client.post("/api/auth/access", json={"code": CODE}, headers=us).status_code == 200
    access.forget("203.0.113.9")
    access.forget("198.51.100.4")


def test_the_proxys_own_chain_is_read_from_the_left(gated):
    """Each hop appends, so the browser's address is the first entry."""
    client = gated
    chain = {"X-Forwarded-For": "203.0.113.50, 70.0.0.1, 10.0.0.9"}
    for _ in range(access.MAX_TRIES + 2):
        client.post("/api/auth/access", json={"code": "guess"}, headers=chain)
    assert client.post("/api/auth/access", json={"code": CODE},
                       headers=chain).status_code == 429
    assert client.post("/api/auth/access", json={"code": CODE},
                       headers={"X-Forwarded-For": "70.0.0.1"}).status_code == 200
    access.forget("203.0.113.50")
    access.forget("70.0.0.1")


def test_the_code_is_compared_in_fixed_time():
    """A prefix of the right code must not get further than any other guess."""
    source = inspect.getsource(access.check)
    assert "hmac.compare_digest" in source


def test_no_gate_without_a_code(env, monkeypatch):
    client, _ = env
    s = get_settings()
    monkeypatch.setattr(s, "auth_mode", "demo")
    monkeypatch.setattr(s, "demo_access_code", "")
    assert client.get("/api/auth/access").json()["code_required"] is False
    client.post("/api/auth/demo-identity", json={"role": "Faculty"})
    assert client.get("/api/me").status_code == 200


# --------------------------------------------------------------------------- #
# The demo identities
# --------------------------------------------------------------------------- #

def test_switching_role_can_be_turned_off(env, monkeypatch):
    client, _ = env
    s = get_settings()
    monkeypatch.setattr(s, "auth_mode", "demo")
    monkeypatch.setattr(s, "demo_access_code", "")
    assert client.post("/api/auth/demo-identity", json={"role": "Faculty"}).status_code == 200
    monkeypatch.setattr(s, "allow_identity_switching", False)
    assert client.post("/api/auth/demo-identity", json={"role": "ProjectTeam"}).status_code == 403
    assert client.get("/api/me").json()["is_team"] is False


def test_the_demo_accounts_are_marked_as_demo_identities(env, monkeypatch):
    client, _ = env
    s = get_settings()
    monkeypatch.setattr(s, "auth_mode", "demo")
    monkeypatch.setattr(s, "demo_access_code", "")
    client.post("/api/auth/demo-identity", json={"role": "Faculty"})
    assert client.get("/api/auth/context").json()["demo_identity"] is True


def test_signing_out_forgets_the_role_but_not_the_code(gated):
    client = gated
    client.post("/api/auth/access", json={"code": CODE})
    client.post("/api/auth/demo-identity", json={"role": "Faculty"})
    assert client.get("/api/me").status_code == 200

    assert client.post("/api/auth/sign-out").status_code == 204
    assert client.get("/api/me").status_code == 401            # no role
    assert client.get("/api/auth/access").json()["code_required"] is False  # still past the gate
