"""The public demo must not end up holding somebody's real work.

The hosted prototype has no sign-in, so anything uploaded to it can be read and
downloaded by anyone with the link. These tests cover the warning that stands
between a teacher's own syllabus and that URL, and the audit script that checks
what is already there.
"""

from __future__ import annotations

from app import upload_scan
from app.config import get_settings
from tests.synth.render import to_docx, to_pdf
from tests.synth.specs import STAT100, build
from tests.test_api_workflow import A

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _with_address(address: str, fmt: str = "docx") -> bytes:
    """A synthetic syllabus whose contact line carries the given address."""
    items = []
    for it in build(STAT100):
        if it[0] == "table":
            rows = [[c.replace("instructor@example.edu", address) if isinstance(c, str) else c for c in row]
                    for row in it[1]]
            items.append((it[0], rows, *it[2:]))
        else:
            items.append(it)
    return to_pdf(items) if fmt == "pdf" else to_docx(items)


def test_a_university_address_is_found_in_a_docx():
    data = _with_address("someone@aurak.ac.ae")
    assert upload_scan.university_addresses("syllabus.docx", data) == ["someone@aurak.ac.ae"]


def test_a_sample_address_is_not_flagged():
    data = _with_address("instructor@example.edu")
    assert upload_scan.university_addresses("syllabus.docx", data) == []


def test_a_university_address_is_found_in_a_pdf():
    data = _with_address("someone@aurak.ac.ae", "pdf")
    assert upload_scan.university_addresses("syllabus.pdf", data) == ["someone@aurak.ac.ae"]


def test_the_public_demo_holds_a_real_syllabus_back_and_offers_a_choice(env, monkeypatch):
    client, _ = env
    monkeypatch.setattr(get_settings(), "auth_mode", "demo")
    client.post("/api/auth/demo-identity", json={"role": "Faculty"})
    data = _with_address("someone@aurak.ac.ae")

    r = client.post("/api/syllabi", headers=A, files={"file": ("real.docx", data, DOCX_MIME)})
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["message"] == upload_scan.WARNING
    assert detail["can_override"] is True
    assert "{" not in detail["message"]

    # It is a warning, not a block: asked again, it goes ahead.
    again = client.post("/api/syllabi?anyway=1", headers=A, files={"file": ("real.docx", data, DOCX_MIME)})
    assert again.status_code == 202, again.text


def test_a_sample_syllabus_uploads_without_a_warning(env, monkeypatch):
    client, _ = env
    monkeypatch.setattr(get_settings(), "auth_mode", "demo")
    client.post("/api/auth/demo-identity", json={"role": "Faculty"})
    data = _with_address("instructor@example.edu")
    r = client.post("/api/syllabi", headers=A, files={"file": ("sample.docx", data, DOCX_MIME)})
    assert r.status_code == 202, r.text


def test_the_warning_is_only_for_the_public_demo(env):
    """A university instance has sign-in, so a real syllabus is the point."""
    client, _ = env
    data = _with_address("someone@aurak.ac.ae")
    r = client.post("/api/syllabi", headers=A, files={"file": ("real.docx", data, DOCX_MIME)})
    assert r.status_code == 202, r.text


# --------------------------------------------------------------------------- #
# The audit script
# --------------------------------------------------------------------------- #

def test_the_audit_tells_invented_people_from_real_ones():
    from scripts.audit_demo_data import looks_real_address, looks_real_name

    assert looks_real_address("Lobna.nassar@aurak.ac.ae", []) == "Lobna.nassar@aurak.ac.ae"
    assert looks_real_address("instructor@example.edu", []) is None
    assert looks_real_address(None, []) is None

    assert looks_real_name("Prof. Mohammed Omari.") is True
    assert looks_real_name("Dr. Placeholder Instructor") is False
    assert looks_real_name("Sample Teacher") is False
    assert looks_real_name("") is False


def test_an_invented_teacher_with_a_sample_address_is_not_a_finding():
    """A demo course should have a name on it, not be anonymous. What makes a
    name a worry is having no reserved address beside it to vouch for it."""
    from scripts.audit_demo_data import has_sample_address, looks_real_name

    assert has_sample_address("noor.rahman@example.edu, Office B-101") is True
    assert has_sample_address("Lobna.nassar@aurak.ac.ae") is False
    assert has_sample_address(None) is False
    # The name alone reads like a person either way; the address decides.
    assert looks_real_name("Dr. Noor Rahman") is True


def test_the_audit_reads_a_sample_file_name_as_a_sample():
    from scripts.audit_demo_data import SAMPLE_FILE

    assert SAMPLE_FILE.search("STAT100_sample.pdf")
    assert SAMPLE_FILE.search("CENG411-synthetic.docx")
    assert not SAMPLE_FILE.search("CSAI 351_Data Science syllabus- Lobna Nassar - Fall 2026.docx")
