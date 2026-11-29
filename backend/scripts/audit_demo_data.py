"""Check that a public demo holds nothing real.

The hosted prototype has no sign-in: anyone with the link can read and download
everything in it. Its banner asks for sample syllabi and made-up student data
only, and this script is how that promise is checked rather than assumed.

It is read-only. It calls the API the same way a visitor's browser does, lists
every course version with its instructor, source file and materials, and flags
anything that does not look invented:

* a university address (``@aurak.ac.ae``, or any domain given with --real-domain);
* an instructor name that is not one of the obvious placeholders;
* a source file or material whose name does not mark it as a sample.

Nothing here deletes anything. Deciding what to remove is a person's job.

Usage::

    cd backend
    uv run python -m scripts.audit_demo_data                     # the live site
    uv run python -m scripts.audit_demo_data --base http://127.0.0.1:8000
    uv run python -m scripts.audit_demo_data --json              # for a diff
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from typing import Any

LIVE = "https://eduforge-api-muqc.onrender.com"

# Addresses that are reserved for examples, so they can never reach a real person.
SAMPLE_DOMAINS = ("example.edu", "example.com", "example.org", "example.net")

# Names the seeds and the synthetic syllabuses use. Anything else is a person
# until a human says otherwise.
PLACEHOLDER_NAMES = re.compile(
    r"\b(placeholder|sample|demo|example|test|invented|fictional|instructor|faculty|staff|lecturer)\b",
    re.I,
)

# A file name that says what it is. Real material rarely does. Underscores and
# digits count as separators, so "STAT100_sample.pdf" is read as a sample.
SAMPLE_FILE = re.compile(r"(?:^|[^A-Za-z])(sample|synthetic|demo|example|placeholder|test)(?:[^A-Za-z]|$)", re.I)

TIMEOUT = 120  # the free backend sleeps; the first call wakes it


def _try(base: str, path: str) -> list:
    """Read a list that may not exist for this course version yet."""
    try:
        return get(base, path) or []
    except urllib.error.HTTPError:
        return []


# A hosted demo answers nothing until the shared code has been entered, and
# shows a teacher only their own courses, so the audit signs in the same way a
# visitor does. It still only reads.
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def get(base: str, path: str) -> Any:
    req = urllib.request.Request(base.rstrip("/") + path, headers={"Accept": "application/json"})
    with _opener.open(req, timeout=TIMEOUT) as r:
        return json.loads(r.read() or "null")


def _post(base: str, path: str, body: dict) -> None:
    req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with _opener.open(req, timeout=TIMEOUT):
        pass


def sign_in(base: str, code: str | None) -> None:
    """Get past the access code, and look as the teacher the demo belongs to."""
    state = get(base, "/api/auth/access")
    if state.get("code_required"):
        if not code:
            raise SystemExit(
                "This instance is behind an access code. Pass --access-code, or set "
                "EDUFORGE_ACCESS_CODE. It is the DEMO_ACCESS_CODE set on the host, and it "
                "is not in this repository.")
        _post(base, "/api/auth/access", {"code": code})
    if state.get("mode") == "demo":
        _post(base, "/api/auth/demo-identity", {"role": "Faculty"})


def looks_real_address(text: str | None, real_domains: list[str]) -> str | None:
    if not text:
        return None
    for address in re.findall(r"[\w.+-]+@[\w.-]+\.\w+", text):
        domain = address.split("@")[-1].lower()
        if domain in SAMPLE_DOMAINS:
            continue
        if not real_domains or domain in real_domains:
            return address
        return address
    return None


def has_sample_address(text: str | None) -> bool:
    """Does this carry an address reserved for examples?"""
    if not text:
        return False
    return any(a.split("@")[-1].lower() in SAMPLE_DOMAINS for a in re.findall(r"[\w.+-]+@[\w.-]+\.\w+", text))


def looks_real_name(name: str | None) -> bool:
    if not name or not name.strip():
        return False
    if PLACEHOLDER_NAMES.search(name):
        return False
    # Two or more words, each starting with a capital: a person's name.
    words = [w for w in re.split(r"[\s.]+", name.strip()) if w]
    real_words = [w for w in words if len(w) > 1 and w[0].isupper()]
    return len(real_words) >= 2


def audit(base: str, real_domains: list[str]) -> dict:
    versions = get(base, "/api/course-versions") or []
    out: list[dict] = []
    for summary in versions:
        cv_id = summary["id"]
        detail = get(base, f"/api/course-versions/{cv_id}")
        record = detail.get("record") or {}
        offering = record.get("offering") or {}
        course = record.get("course") or {}
        name = offering.get("instructor_name")
        contact = offering.get("instructor_contact")
        filename = summary.get("source_filename") or ""

        try:
            materials = get(base, f"/api/course-versions/{cv_id}/materials") or []
        except urllib.error.HTTPError:
            materials = []  # not confirmed yet, so it has no materials page
        # What else would go with this course version, so a person can see the
        # whole cost of removing it before they decide.
        drafts = _try(base, f"/api/course-versions/{cv_id}/drafts")
        forms = _try(base, f"/api/course-versions/{cv_id}/forms")
        sections = _try(base, f"/api/grading/course-versions/{cv_id}/sections")

        problems: list[str] = []
        address = looks_real_address(contact, real_domains) or looks_real_address(name, real_domains)
        if address:
            problems.append(f"instructor address {address} is not a sample address")
        # A name that reads like a person is what a good demo has: the courses
        # are invented, not anonymous. What makes a name a worry is having no
        # reserved address beside it to vouch for it.
        vouched = has_sample_address(contact) or has_sample_address(name)
        if looks_real_name(name) and not vouched:
            problems.append(f"instructor name {name!r} looks like a real person, "
                            f"and no sample address says otherwise")
        if looks_real_address(filename, real_domains) or (filename and not SAMPLE_FILE.search(filename)):
            problems.append(f"file name {filename!r} is not marked as a sample")
        for m in materials:
            if not SAMPLE_FILE.search(m.get("title") or "") and not SAMPLE_FILE.search(m.get("filename") or ""):
                problems.append(f"material {m.get('filename')!r} is not marked as a sample")

        out.append({
            "course_version_id": cv_id,
            "course": f"{course.get('code') or summary.get('course_code') or '?'} "
                      f"{course.get('title') or summary.get('course_title') or ''}".strip(),
            "term": summary.get("term"),
            "status": summary.get("status"),
            "instructor_name": name,
            "instructor_contact": contact,
            "source_filename": filename or None,
            "materials": [{"id": m["id"], "title": m.get("title"), "filename": m.get("filename"),
                           "kind": m.get("kind")} for m in materials],
            "questions": len(drafts),
            "quizzes": [{"id": f["id"], "name": f"{f.get('assessment_name')} {f.get('version_label')}",
                         "questions": f.get("question_count"), "status": f.get("status")} for f in forms],
            "classes": [{"id": k["id"], "label": k.get("label"), "students": k.get("students")}
                        for k in sections],
            "problems": problems,
        })
    return {"base": base, "course_versions": out,
            "flagged": [c["course_version_id"] for c in out if c["problems"]]}


def report(result: dict) -> None:
    print(f"Demo data on {result['base']}\n")
    for c in result["course_versions"]:
        mark = "REAL?" if c["problems"] else "ok   "
        print(f"{mark} course version {c['course_version_id']}: {c['course']} ({c['term'] or 'no term'}, "
              f"{c['status']})")
        print(f"        instructor: {c['instructor_name'] or '(none read)'} "
              f"<{c['instructor_contact'] or 'no contact'}>")
        print(f"        file:       {c['source_filename'] or '(none)'}")
        if c["materials"]:
            for m in c["materials"]:
                print(f"        material:   {m['filename']} ({m['kind']})")
        else:
            print("        material:   none")
        print(f"        goes with it: {c['questions']} question(s), "
              f"{len(c['quizzes'])} quiz(zes), {len(c['classes'])} class(es)")
        for q in c["quizzes"]:
            print(f"          quiz:     {q['name']} - {q['questions']} questions, {q['status']}")
        for k in c["classes"]:
            print(f"          class:    {k['label']} - {k['students']} students")
        for p in c["problems"]:
            print(f"        -> {p}")
        print()
    flagged = result["flagged"]
    if flagged:
        print(f"{len(flagged)} course version(s) hold something that does not look invented: "
              f"{', '.join(str(i) for i in flagged)}.")
        print("Nothing has been changed. Decide what to remove before deleting anything.")
    else:
        print("Nothing real found.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=LIVE, help="API base URL (default: the live prototype)")
    ap.add_argument("--real-domain", action="append", default=[],
                    help="a domain that belongs to real people (default: flag every non-sample domain)")
    ap.add_argument("--json", action="store_true", help="print the findings as JSON")
    ap.add_argument("--access-code", default=os.environ.get("EDUFORGE_ACCESS_CODE"),
                    help="The shared code in front of a hosted demo (or EDUFORGE_ACCESS_CODE).")
    args = ap.parse_args(argv)

    sign_in(args.base, args.access_code)
    result = audit(args.base, [d.lower() for d in args.real_domain])
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        report(result)
    return 1 if result["flagged"] else 0


if __name__ == "__main__":
    sys.exit(main())
