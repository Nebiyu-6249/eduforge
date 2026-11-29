"""Hosted-prototype settings: AUTH_MODE=open and STORAGE_BACKEND=db."""

from __future__ import annotations

import shutil

from sqlalchemy import select

from app.config import get_settings
from app.models import StoredBlob
from tests.synth.specs import STAT100
from tests.test_api_workflow import upload


def test_the_hosted_demo_asks_for_a_role_rather_than_a_password(env, monkeypatch):
    """No sign-in on the prototype, but not nobody either: a visitor says which
    role they are looking at it as, and every permission is still checked."""
    client, _ = env
    s = get_settings()
    monkeypatch.setattr(s, "auth_mode", "demo")
    monkeypatch.setattr(s, "notice", "Prototype: use made-up data only.")

    state = client.get("/api/auth/access").json()
    assert state["mode"] == "demo" and state["code_required"] is False
    assert state["notice"].startswith("Prototype")
    assert [r["role"] for r in state["demo"]["roles"]] == ["Faculty", "ProgramCoordinator", "ProjectTeam"]

    # Until a role is picked, nothing answers.
    assert client.get("/api/me").status_code == 401
    ctx = client.get("/api/auth/context").json()
    assert ctx["signed_in"] is False and ctx["error"] == "pick_a_role"

    assert client.post("/api/auth/demo-identity", json={"role": "Faculty"}).json()["role"] == "Faculty"
    me = client.get("/api/me").json()
    assert me["email"] == "demo.teacher@prototype.eduforge" and me["is_team"] is False
    assert client.get("/api/team/metrics").status_code == 403

    # Switching role needs no sign-out, and the new role is the one that counts.
    client.post("/api/auth/demo-identity", json={"role": "ProjectTeam"})
    assert client.get("/api/me").json()["is_team"] is True
    client.post("/api/auth/demo-identity", json={"role": "ProgramCoordinator"})
    assert client.get("/api/course-versions").status_code == 403

    assert client.post("/api/auth/demo-identity", json={"role": "Nonsense"}).status_code == 422


def test_db_storage_survives_a_wiped_disk(env, monkeypatch):
    client, Session = env
    s = get_settings()
    monkeypatch.setattr(s, "storage_backend", "db")
    v = upload(client, STAT100, "pdf")
    with Session() as db:
        assert db.scalar(select(StoredBlob)) is not None
    shutil.rmtree(s.storage_dir, ignore_errors=True)  # what a free host does on restart
    from tests.test_api_workflow import A

    src = client.get(f"/api/course-versions/{v['id']}/source", headers=A)
    assert src.status_code == 200 and src.content[:5] == b"%PDF-"
    page = client.get(f"/api/course-versions/{v['id']}/source/pages/1", headers=A)
    assert page.status_code == 200 and page.headers["content-type"] == "image/png"
