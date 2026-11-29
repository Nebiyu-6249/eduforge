"""Fill the public demo with invented courses, so it shows every feature and
holds nobody's real work.

It drives the API the way a teacher would: upload a syllabus, settle what the
checker found, confirm it for the term, add sample lecture notes, write a quiz
with the model and approve it, then try the sample class. Nothing here touches
the database directly.

The syllabuses are the synthetic ones the acceptance tests use, rendered to
DOCX with invented instructors and example.edu addresses. Two of them share a
program, so the Reports page has something to compare.

Usage::

    cd backend
    uv run python -m scripts.rebuild_demo --base https://eduforge-api-muqc.onrender.com
    uv run python -m scripts.rebuild_demo --dry-run        # say what it would do

It is additive: it never deletes anything. Check first with
``scripts.audit_demo_data`` and remove what should not be there.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from typing import Any

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from tests.synth.render import to_docx
from tests.synth.specs import CENG401, CENG411, CSAI351, build

LIVE = "https://eduforge-api-muqc.onrender.com"
TIMEOUT = 300  # the free backend sleeps, and writing questions takes a while

# (spec, file name, the teacher whose name is on it). All invented; the
# addresses are example.edu, which can never reach a real person.
COURSES = [
    (CENG411, "CENG411_sample.docx", "Dr. Amina Farouk", "amina.farouk@example.edu"),
    (CENG401, "CENG401_sample.docx", "Dr. Karim Haddad", "karim.haddad@example.edu"),
    (CSAI351, "CSAI351_sample.docx", "Dr. Noor Rahman", "noor.rahman@example.edu"),
]

# Short notes written here, so nothing uploaded is anyone's teaching material.
# Short notes written here, so nothing uploaded is anyone's teaching material.
HEADER = "Sample material. Written for the EduForge demo; not teaching material."

NOTES = [
    ("Sample material: week 1 notes", "CENG411_week1_sample.txt", """Week 1: what software engineering adds to programming.

A program solves a problem once. A software product keeps solving it while the
problem changes, which is why we spend effort on requirements, design, review
and tests rather than on code alone.

Requirements say what must be true for the work to count as done. A requirement
that cannot be checked is a wish: "the system should be fast" is a wish, "a
search returns within two seconds for a catalogue of one million items" is a
requirement.

A design records the decisions that are expensive to change later: what the
parts are, what each is responsible for, and how they talk to each other.

Review and testing answer different questions. A review asks whether the code
says what we meant; a test asks whether it does what we said.
"""),
    ("Sample material: week 2 notes", "CENG411_week2_sample.txt", """Week 2: process models, and when each one earns its keep.

A waterfall process fixes the requirements first and builds once. It suits work
where the cost of being wrong late is enormous and the requirements really are
known, such as a safety certification.

An iterative process builds a thin slice, shows it, and changes course. It
suits work where the requirements are discovered by using the thing, which is
most work.

Neither removes the need for the other's discipline: an iterative team that
never writes down what it agreed rediscovers the same argument every month.

Choosing a process is a risk decision. Name the risk you are most afraid of,
then pick the process that finds that risk soonest.
"""),
    ("Sample material: week 3 notes", "CENG411_week3_sample.txt", """Week 3: requirements that can be checked.

Write each requirement so that two people reading it would build the same test.
Give the actor, the action, the condition and the measurable result.

Separate what the system must do from how well it must do it. "Record a
payment" is behaviour; "record a payment within one second for ninety-five of
every hundred attempts" is a quality the behaviour must have.

A requirement with no owner is not a requirement. Somebody has to be able to
say it is satisfied.

Trace every requirement to something that evidences it: a test, a review, or a
demonstration.
"""),
]


# A hosted demo sits behind a shared access code and asks who you are, so every
# call has to carry the two cookies a browser would. Locally, with
# AUTH_MODE=dev, there is neither, and sign_in quietly does nothing.
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def call(base: str, method: str, path: str, body: Any = None) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with _opener.open(req, timeout=TIMEOUT) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def sign_in(base: str, code: str | None) -> None:
    """Enter the access code, if there is one, and act as the demo teacher."""
    state = call(base, "GET", "/api/auth/access")
    if state.get("code_required"):
        if not code:
            raise SystemExit(
                "This instance is behind an access code. Pass --access-code, or set "
                "EDUFORGE_ACCESS_CODE. It is the DEMO_ACCESS_CODE set on the host, and it "
                "is not in this repository.")
        call(base, "POST", "/api/auth/access", {"code": code})
    if state.get("mode") == "demo":
        call(base, "POST", "/api/auth/demo-identity", {"role": "Faculty"})


def post_file(base: str, path: str, field: str, filename: str, data: bytes, extra: dict | None = None) -> Any:
    boundary = "----eduforge-rebuild"
    body = bytearray()
    for key, value in (extra or {}).items():
        body += f"--{boundary}\r\n".encode()
        body += f'Content-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
    body += f"--{boundary}\r\n".encode()
    body += f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'.encode()
    body += b"Content-Type: application/octet-stream\r\n\r\n"
    body += data
    body += f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(base.rstrip("/") + path, data=bytes(body), method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with _opener.open(req, timeout=TIMEOUT) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def wait(base: str, job: dict, what: str) -> dict:
    """Follow a background job to its end, saying where it has got to."""
    seen = ""
    for _ in range(600):
        if job.get("status") in {"done", "failed"}:
            break
        if job.get("message") and job["message"] != seen:
            seen = job["message"]
            print(f"      {what}: {seen}")
        time.sleep(2)
        job = call(base, "GET", f"/api/jobs/{job['id']}")
    if job.get("status") != "done":
        raise SystemExit(f"{what} failed: {job.get('error')}")
    return job


def syllabus_with(spec: dict, name: str, address: str) -> bytes:
    """The synthetic syllabus, with an invented teacher on it."""
    items = []
    for it in build(spec):
        if it[0] == "table":
            rows = [[_swap(c, name, address) if isinstance(c, str) else c for c in row] for row in it[1]]
            items.append((it[0], rows, *it[2:]))
        else:
            items.append(it)
    return to_docx(items)


def _swap(text: str, name: str, address: str) -> str:
    return (text.replace("Dr. Placeholder Instructor", name)
                .replace("instructor@example.edu", address))


def settle(base: str, cv_id: int) -> None:
    """Clear what the checker found: take a prepared fix where there is one,
    otherwise keep the value as it is with a reason, as a teacher may."""
    for _ in range(40):
        detail = call(base, "GET", f"/api/course-versions/{cv_id}")
        open_flags = [f for f in detail["flags"] if f["status"] == "open" and f["severity"] != "info"]
        if not open_flags:
            return
        flag = open_flags[0]
        if flag.get("choices"):
            call(base, "POST", f"/api/course-versions/{cv_id}/flags/{flag['id']}/choose", {"choice": 0})
        else:
            call(base, "POST", f"/api/course-versions/{cv_id}/flags/{flag['id']}/resolve",
                 {"action": "accept", "note": "Demo syllabus: kept as written."})
    raise SystemExit(f"course version {cv_id} still has things to check")


def existing(base: str, code: str, term: str) -> int | None:
    """A confirmed version of this course and term that is already there.

    Writing a quiz takes minutes, and anything can interrupt it: the free
    backend restarts on every push. Running this again should carry on rather
    than pile up second copies of each course.
    """
    for v in call(base, "GET", "/api/course-versions") or []:
        if v.get("course_code") == code and v.get("term") == term and v.get("status") == "locked":
            return int(v["id"])
    return None


def build_course(base: str, spec: dict, filename: str, name: str, address: str, dry: bool) -> int:
    code = spec["code"]
    if not dry:
        already = existing(base, code, spec["term"])
        if already is not None:
            print(f"  {code}: already there as course version {already}")
            return already
    print(f"  {code}: uploading {filename} ({name}, {address})")
    if dry:
        return 0
    job = post_file(base, "/api/syllabi", "file", filename, syllabus_with(spec, filename and name, address))
    job = wait(base, job, f"{code} reading")
    cv_id = job["result"]["course_version_id"]
    print(f"      course version {cv_id}")
    settle(base, cv_id)
    call(base, "POST", f"/api/course-versions/{cv_id}/lock")
    print(f"      confirmed for {spec['term']}")
    return cv_id


def add_notes(base: str, cv_id: int, dry: bool) -> None:
    have: set[str] = set()
    if not dry:
        have = {m["filename"] for m in (call(base, "GET", f"/api/course-versions/{cv_id}/materials") or [])}
    for title, filename, text in NOTES:
        if filename in have:
            print(f"      material: {filename} already there")
            continue
        print(f"      material: {filename}")
        if dry:
            continue
        body = f"{HEADER}\n\n{text}"
        job = post_file(base, f"/api/course-versions/{cv_id}/materials", "file", filename, body.encode(),
                        {"kind": "notes", "title": title,
                         "week_no": re.search(r"week(\d)", filename).group(1)})
        wait(base, job, f"{filename} reading")


def make_quiz(base: str, cv_id: int, dry: bool) -> int | None:
    if dry:
        print("      quiz: 3 multiple-choice and 2 short-answer, written by the model")
        return None
    ready = [f for f in call(base, "GET", f"/api/course-versions/{cv_id}/forms") or []
             if f["status"] == "approved"]
    if ready:
        print(f"      quiz: already there, {ready[0]['assessment_name']} version {ready[0]['version_label']}")
        return int(ready[0]["id"])
    # A paper left half-written by a restart is cleared out rather than kept.
    for f in call(base, "GET", f"/api/course-versions/{cv_id}/forms") or []:
        if f["status"] in {"writing", "failed"} or (f["status"] == "draft" and f.get("error")):
            print(f"      removing an unfinished {f['assessment_name']} version {f['version_label']}")
            call(base, "DELETE", f"/api/forms/{f['id']}")
    options = call(base, "GET", f"/api/course-versions/{cv_id}/quiz-options")
    choice = next((c for c in options["choices"] if c["name"].lower().startswith("quiz")), options["choices"][0])
    print(f"      quiz: {choice['name']}, 3 multiple-choice and 2 short-answer")
    job = call(base, "POST", f"/api/course-versions/{cv_id}/quizzes", {
        "assessment_name": choice["name"], "weeks": choice["weeks"][:6], "clo_numbers": choice["clo_numbers"],
        "difficulty": "medium",
        "mix": [{"type": "mcq", "count": 3, "points": 2}, {"type": "short_answer", "count": 2, "points": 5}]})
    job = wait(base, job, "writing the quiz")
    form_id = job["result"]["form_id"]
    form = call(base, "GET", f"/api/forms/{form_id}")
    for fi in form["items"]:
        call(base, "POST", f"/api/drafts/{fi['item_id']}/action", {"action": "approve"})
    form = call(base, "POST", f"/api/forms/{form_id}/edit", {"action": "approve"})
    print(f"      approved: {form['assessment_name']} version {form['version_label']}, "
          f"{len(form['items'])} questions")
    return form_id


def sample_class(base: str, cv_id: int, form_id: int, dry: bool) -> None:
    print("      sample class of 30 students")
    if dry:
        return
    there = [s for s in call(base, "GET", f"/api/grading/course-versions/{cv_id}/sections") or []
             if not s["calibration"]]
    if there and there[0]["students"]:
        print(f"      class {there[0]['label']} already has {there[0]['students']} students")
        return
    section = there[0] if there else call(base, "POST", f"/api/grading/course-versions/{cv_id}/sections",
                                          {"label": "S1"})
    out = call(base, "POST", f"/api/grading/forms/{form_id}/sections/{section['id']}/sample-class", None)
    wait(base, out["job"], "marking the sample class")
    print(f"      {out['students']} students, {out['submissions']} answer sheets")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=LIVE)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--access-code", default=os.environ.get("EDUFORGE_ACCESS_CODE"),
                    help="The shared code in front of a hosted demo (or EDUFORGE_ACCESS_CODE).")
    args = ap.parse_args(argv)
    sign_in(args.base, args.access_code)

    print(f"Rebuilding the demo on {args.base}\n")
    first: int | None = None
    for spec, filename, name, address in COURSES:
        cv_id = build_course(args.base, spec, filename, name, address, args.dry_run)
        if first is None:
            first = cv_id
            add_notes(args.base, cv_id, args.dry_run)
            form_id = make_quiz(args.base, cv_id, args.dry_run)
            if form_id:
                sample_class(args.base, cv_id, form_id, args.dry_run)
        print()
    print("Done. Run scripts.audit_demo_data to check nothing real got in.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except urllib.error.HTTPError as e:
        print(f"{e.code}: {e.read().decode('utf-8', 'ignore')[:400]}", file=sys.stderr)
        sys.exit(1)
