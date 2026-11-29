# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48"]
# ///
"""Record the twelve scenes that show the running application.

Every screen here is the real app against a local database with invented data
in it. Waiting is shortened, never faked: a shortened stretch is marked on the
frame while it is shortened.

    uv run demo/final/record.py            # all of it
    uv run demo/final/record.py 7 8        # only those scenes, to try something
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = HERE / "work"
sys.path.insert(0, str(HERE))

from capture import VIEW_H, VIEW_W, Camera  # noqa: E402

SITE = "http://localhost:5173/"
CODE = "demo-video"
SYLLABUS = WORK / "CENG411_sample.docx"
NOTES_DIR = WORK / "notes"
DOWNLOADS = WORK / "downloads"


# --------------------------------------------------------------------------- #
# Getting to a known place, off camera
# --------------------------------------------------------------------------- #

def enter(page, role: str = "Teacher") -> None:
    """Past the access code and into a role, without recording any of it."""
    page.goto(SITE, wait_until="networkidle")
    if page.locator("#access-code").count():
        page.fill("#access-code", CODE)
        page.keyboard.press("Enter")
        page.wait_for_selector("text=Who are you looking at this as?", timeout=30000)
    if page.locator("text=Who are you looking at this as?").count():
        page.get_by_role("button", name=role, exact=False).first.click()
    page.wait_for_timeout(2500)


def api(page, method: str, path: str, body=None):
    return page.evaluate(
        """async ([m, p, b]) => {
             const r = await fetch(p, {
               method: m, credentials: 'include',
               headers: b === null ? {} : {'Content-Type': 'application/json'},
               body: b === null ? undefined : JSON.stringify(b),
             });
             const text = await r.text();
             try { return JSON.parse(text); } catch { return text; }
           }""",
        [method, path, body],
    )


def wait_for(ready, what: str, timeout: float = 600.0, every: float = 1.0) -> None:
    """Poll until `ready()` is true, or give up saying what we were waiting for."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if ready():
            return
        time.sleep(every)
    raise SystemExit(f"Gave up waiting for {what} after {timeout:.0f} seconds.")


def has_ceng411(page) -> bool:
    rows = api(page, "GET", "/api/course-versions?include_superseded=true")
    if not isinstance(rows, list):
        return False
    return any((v.get("course_code") or "").replace(" ", "") == "CENG411" for v in rows)


def ceng411_id(page) -> int:
    rows = api(page, "GET", "/api/course-versions?include_superseded=true")
    for v in rows:
        if (v.get("course_code") or "").replace(" ", "") == "CENG411":
            return v["id"]
    raise SystemExit("CENG 411 is not in the database. Upload it, or run scene 6 first.")


def stat100_id(page) -> int:
    rows = api(page, "GET", "/api/course-versions?include_superseded=true")
    for v in rows:
        if (v.get("course_code") or "").replace(" ", "") == "STAT100":
            return v["id"]
    raise SystemExit("STAT 100 is not in the database. Run prepare.py.")


# --------------------------------------------------------------------------- #
# The scenes
# --------------------------------------------------------------------------- #

def scene04(cam) -> None:
    """The access code, then who you are looking at it as."""
    page = cam.page
    page.context.clear_cookies()
    page.goto(SITE, wait_until="networkidle")
    page.wait_for_selector("#access-code")
    page.wait_for_timeout(400)

    cam.start(4, "Access and roles")
    cam.pause(1.0)
    cam.click("#access-code")
    cam.type(CODE)
    cam.pause(0.5)
    cam.click("button.primary")
    page.wait_for_selector("text=Who are you looking at this as?", timeout=30000)
    cam.pause(1.0)

    # Hover each card as the narration names it.
    for i in range(3):
        cam.hover(".pick", nth=i, hold=900)
    cam.pause(0.4)
    cam.click(".pick", nth=0)                     # Teacher
    page.wait_for_selector("text=Welcome back", timeout=30000)
    cam.pause(1.4)
    cam.stop()


def scene05(cam) -> None:
    """The dashboard, and what it says needs attention."""
    page = cam.page
    page.goto(SITE, wait_until="networkidle")
    page.wait_for_selector("text=Welcome back")
    page.wait_for_timeout(1800)

    cam.start(5, "Dashboard")
    cam.pause(1.2)
    cam.zoom_on(".grid-4", seconds=6.0, scale=1.45, pad=18)
    cam.pause(1.6)
    cam.stop()


def scene06(cam) -> None:
    """Uploading the syllabus for the course this submission is for."""
    page = cam.page
    page.goto(SITE + "courses", wait_until="networkidle")
    page.wait_for_timeout(1500)

    cam.start(6, "Upload the syllabus")
    cam.pause(0.8)
    # The button opens the file picker; the file is handed to the input
    # directly, because an operating-system dialog is not part of the app.
    x, y = cam._centre("button.primary")
    cam.move(x, y)
    cam.ripple(x, y)
    cam.pause(0.3)
    page.set_input_files("input[type=file]", str(SYLLABUS))

    with cam.fast(target=5.0):
        page.wait_for_selector("text=/Reading|Checking|Queued/", timeout=60000)
        cam.pause(1.0)
        # Wait on the course arriving, not on words that happen to be on the
        # page: "Ready" turns up in more than one place while a file is read.
        # Polled from here, because wait_for_function does not await a promise,
        # so an async predicate is true the instant it is called.
        wait_for(lambda: has_ceng411(page), "the syllabus to be read")
        cam.pause(1.5)

    cv = ceng411_id(page)
    page.goto(f"{SITE}v/{cv}/syllabus", wait_until="networkidle")
    page.wait_for_timeout(2200)
    cam.pause(1.6)
    # The course details, then the outcomes, then the weekly plan: the things
    # the narration is listing while this plays.
    for tab in ("Learning outcomes", "Weekly plan", "Program outcomes"):
        cam.click(f"nav.tabs button:has-text('{tab}')", ms=560, settle=300)
        cam.pause(1.8)
    cam.pause(1.0)
    cam.stop()


def scene07(cam) -> None:
    """What thirteen rules found when they read the syllabus against itself."""
    page = cam.page
    cv = ceng411_id(page)
    page.goto(f"{SITE}v/{cv}", wait_until="networkidle")
    page.wait_for_selector("text=Things to check", timeout=30000)
    page.wait_for_timeout(1500)

    cam.start(7, "Things to check")
    cam.pause(1.0)
    cam.scroll(430, seconds=2.2)
    cam.pause(0.6)

    midterm = page.locator("article.check", has_text="two different weights").first
    homework = page.locator("article.check", has_text="missing from one of the tables").last
    midterm.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    cam.zoom_on(midterm.bounding_box(), seconds=6.0, scale=1.5)

    homework.scroll_into_view_if_needed()
    page.wait_for_timeout(700)
    cam.zoom_on(homework.bounding_box(), seconds=6.0, scale=1.5)
    cam.pause(1.2)
    cam.stop()


def scene08a(cam) -> None:
    """Fixing one finding, and keeping another with a reason."""
    page = cam.page
    cv = ceng411_id(page)
    page.goto(f"{SITE}v/{cv}", wait_until="networkidle")
    page.wait_for_selector("text=Things to check")
    page.wait_for_timeout(1200)

    cam.start(8, "Fix and confirm", part=1)
    midterm = page.locator("article.check", has_text="two different weights").first
    midterm.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    cam.pause(0.5)

    cam.click("article.check:has-text('two different weights') button.primary")
    page.wait_for_selector("dialog, .modal", timeout=15000)
    cam.pause(1.1)
    cam.click("label.choice", nth=0)              # Use 25% everywhere
    cam.pause(0.5)
    cam.click("button.primary:has-text('Save')")
    with cam.fast(target=2.5):
        page.wait_for_selector("dialog, .modal", state="detached", timeout=120000)
        page.wait_for_timeout(1400)
        cam.pause(0.4)

    homework = page.locator("article.check", has_text="missing from one of the tables").last
    homework.scroll_into_view_if_needed()
    page.wait_for_timeout(600)
    cam.click("article.check:has-text('missing from one of the tables') button.link", nth=-1)
    page.wait_for_selector("#keep-note", timeout=15000)
    cam.pause(0.6)
    cam.click("#keep-note")
    cam.type("Homework is graded under Other Activities.", cps=16)
    cam.pause(0.4)
    cam.click("button.primary:has-text('Keep as it is')")
    with cam.fast(target=2.5):
        page.wait_for_selector("#keep-note", state="detached", timeout=120000)
        page.wait_for_timeout(1400)
        cam.pause(0.4)

    # The edit log, in plain English. It is a tab of the syllabus view.
    page.goto(f"{SITE}v/{cv}/syllabus", wait_until="networkidle")
    page.wait_for_timeout(900)
    cam.click("nav.tabs button:has-text('Changes you made')", ms=560)
    page.wait_for_timeout(700)
    cam.pause(1.8)
    cam.stop()


def scene08b(cam) -> None:
    """After the rest are settled off camera: confirming for the term."""
    page = cam.page
    cv = ceng411_id(page)

    # Settle what is left the same way the buttons do, between the two takes.
    detail = api(page, "GET", f"/api/course-versions/{cv}")
    for flag in detail["flags"]:
        if flag["status"] == "open":
            api(page, "POST", f"/api/course-versions/{cv}/flags/{flag['id']}/resolve",
                {"action": "accept", "note": "Checked with the department."})

    page.goto(f"{SITE}v/{cv}", wait_until="networkidle")
    page.wait_for_selector("text=Things to check")
    page.wait_for_timeout(1600)

    cam.start(8, "Fix and confirm", part=2)
    cam.pause(1.0)
    cam.click("button:has-text('Confirm syllabus for this term')")
    page.wait_for_timeout(2800)
    if api(page, "GET", f"/api/course-versions/{cv}")["status"] != "locked":
        raise SystemExit("The syllabus was not confirmed; scene 8 would show nothing happening.")
    cam.pause(2.0)
    cam.stop()


def scene09(cam) -> None:
    """Adding the teacher's own notes, so questions can be grounded in them."""
    page = cam.page
    cv = ceng411_id(page)
    page.goto(f"{SITE}v/{cv}/materials", wait_until="networkidle")
    page.wait_for_timeout(1500)

    files = sorted(str(p) for p in NOTES_DIR.glob("*.txt"))
    cam.start(9, "Slides and notes")
    cam.pause(0.8)
    x, y = cam._centre("button.primary:has-text('Choose files')")
    cam.move(x, y)
    cam.ripple(x, y)
    cam.pause(0.3)
    page.set_input_files("#m-files", files)

    with cam.fast(target=4.0):
        page.wait_for_timeout(1200)
        page.wait_for_function(
            "() => (document.body.innerText.match(/Ready/g) || []).length >= 3", timeout=240000)
        cam.pause(1.0)
    cam.pause(2.2)
    cam.stop()


def scene10(cam) -> None:
    """Preparing the first homework from the syllabus."""
    page = cam.page
    cv = ceng411_id(page)
    page.goto(f"{SITE}v/{cv}/quiz", wait_until="networkidle")
    page.wait_for_timeout(1400)

    cam.start(10, "Create a quiz")
    cam.pause(0.7)
    cam.click("button:has-text('New quiz or exam'), a:has-text('New quiz or exam')")
    page.wait_for_selector("text=What are you making?", timeout=20000)
    cam.pause(0.8)

    cam.click(".pick-grid button.pick:has-text('HW1')")
    cam.pause(0.7)
    cam.click("button:has-text('Continue')")
    page.wait_for_selector("text=What should it cover?", timeout=20000)
    cam.pause(1.6)                                  # the weeks and outcomes, already filled in
    cam.click("button:has-text('Continue')")
    page.wait_for_selector("text=How many of each type?", timeout=20000)
    cam.pause(0.6)

    for _ in range(3):
        cam.click("button[aria-label='One more Multiple-choice question']", ms=380, settle=220)
    for _ in range(2):
        cam.click("button[aria-label='One more Short-answer question']", ms=380, settle=220)
    cam.zoom_on("table.grid", seconds=2.6, scale=1.3, pad=14)

    cam.click("button:has-text('Continue')")
    page.wait_for_selector("text=Write the questions", timeout=20000)
    cam.pause(0.8)
    cam.click("button.primary:has-text('Create')")

    with cam.fast(target=5.0):
        page.wait_for_selector(".review-bar", timeout=900000)
        page.wait_for_timeout(1500)
        cam.pause(1.2)
    cam.pause(1.4)
    cam.stop()


def scene11(cam) -> None:
    """The checks each draft arrives with, an edit, and the approvals."""
    page = cam.page
    cv = ceng411_id(page)
    forms = api(page, "GET", f"/api/course-versions/{cv}/forms")
    form = forms[0]["id"]
    page.goto(f"{SITE}v/{cv}/quiz/{form}", wait_until="networkidle")
    page.wait_for_selector(".review-bar", timeout=900000)
    page.wait_for_timeout(2000)

    cam.start(11, "Review and approve")
    cam.pause(0.8)
    cam.scroll(560, seconds=2.0)
    cam.pause(0.4)

    # The two checks the narration names: the independent re-solve, and whether
    # the question fits the outcome it was written for.
    checks = page.locator("text=/checked independently|Check the outcome|agrees/").first
    if checks.count() and checks.bounding_box():
        checks.scroll_into_view_if_needed()
        page.wait_for_timeout(700)
        box = checks.bounding_box()
        cam.zoom_on({"x": max(box["x"] - 30, 0), "y": max(box["y"] - 120, 0),
                     "width": max(box["width"] + 60, 900), "height": 260},
                    seconds=4.2, scale=1.5)
    else:
        cam.pause(5.0)

    # One edit, so the viewer sees that the teacher is the one deciding.
    page.get_by_role("button", name="Edit").first.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    cam.click("button:text-is('Edit')", nth=0)
    page.wait_for_selector("#q-stem", timeout=20000)
    cam.pause(0.8)
    cam.click("#q-stem")
    page.keyboard.press("End")
    cam.type(" Explain your choice in one sentence.")
    cam.pause(0.7)
    cam.click("button.primary:has-text('Save')")
    with cam.fast(target=4.0):
        page.wait_for_timeout(1500)
        page.wait_for_function(
            """() => {
                 const b = [...document.querySelectorAll('button')]
                   .find(x => x.textContent.includes('Approve all that passed'));
                 return !b || !b.disabled;
               }""",
            timeout=900000)
        cam.pause(0.8)

    # Then the approvals. One is worth watching; five in a row is not, so the
    # repetition is shortened and labelled.
    bulk = page.get_by_role("button", name="Approve all that passed the checks")
    if bulk.count():
        bulk.first.scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        cam.click("button:has-text('Approve all that passed the checks')", ms=560, settle=200)

    # Each approval goes to the server and comes back; the buttons are off
    # while it does. One of those is worth watching and six are not.
    with cam.fast(target=4.0):
        page.wait_for_timeout(1500)
        for _ in range(6):
            one = page.get_by_role("button", name="Approve", exact=True)
            if not one.count():
                break
            one.first.scroll_into_view_if_needed()
            page.wait_for_timeout(250)
            one.first.click()
            page.wait_for_timeout(1300)
        cam.pause(0.6)

    paper = page.get_by_role("button", name="Approve this paper")
    if paper.count():
        paper.first.scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        cam.click("button:has-text('Approve this paper')", ms=560, settle=200)
        with cam.fast(target=2.5):
            page.wait_for_timeout(2600)
    cam.pause(1.2)
    cam.stop()


def scene12(cam) -> None:
    """The paper and the key, as two files."""
    page = cam.page
    cv = ceng411_id(page)
    forms = api(page, "GET", f"/api/course-versions/{cv}/forms")
    form = forms[0]["id"]
    page.goto(f"{SITE}v/{cv}/quiz/{form}", wait_until="networkidle")
    page.wait_for_timeout(1800)
    DOWNLOADS.mkdir(parents=True, exist_ok=True)

    if not page.locator("h2:has-text('Download')").count():
        raise SystemExit("The paper is not approved, so there is nothing to download. "
                         "Record scene 11 first.")

    cam.start(12, "Download")
    cam.pause(0.6)
    page.locator("h2:has-text('Download')").first.scroll_into_view_if_needed()
    page.wait_for_timeout(700)

    for label, nth, name in (("Word", 0, "question_paper.docx"), ("Word", 1, "answer_key.docx"),
                             ("PDF", 0, "question_paper.pdf"), ("PDF", 1, "answer_key.pdf")):
        buttons = page.get_by_role("button", name=label, exact=True)
        if buttons.count() <= nth:
            continue
        try:
            with page.expect_download(timeout=90000) as got:
                cam.click(f"button:text-is('{label}')", nth=nth, ms=520, settle=260)
            got.value.save_as(str(DOWNLOADS / name))
        except Exception as e:  # noqa: BLE001
            print(f"    {name}: {e}", flush=True)
    cam.pause(2.0)
    cam.stop()


def scene13(cam) -> None:
    """A look at marking, and at the Blackboard connection."""
    page = cam.page
    cv = stat100_id(page)
    page.goto(f"{SITE}v/{cv}/grading", wait_until="networkidle")
    page.wait_for_timeout(3000)

    cam.start(13, "Marking and Blackboard")
    cam.pause(1.0)
    cam.scroll(700, seconds=4.5)
    cam.pause(1.0)
    cam.scroll(700, seconds=4.5)
    cam.pause(1.2)

    page.goto(f"{SITE}v/{cv}/blackboard", wait_until="networkidle")
    page.wait_for_timeout(2600)
    cam.pause(5.2)
    cam.stop()


def scene14(cam) -> None:
    """The read-only view a department head gets."""
    page = cam.page
    page.goto(SITE, wait_until="networkidle")
    page.wait_for_timeout(1500)

    cam.start(14, "Program coordinator")
    cam.pause(0.8)
    x, y = cam._centre("select#role-switch")
    cam.move(x, y)
    cam.ripple(x, y)
    page.select_option("select#role-switch", label="Program coordinator")
    page.wait_for_timeout(3200)
    cam.pause(1.6)

    # The program both CENG 401 and CENG 411 belong to.
    for label in ("Computer Engineering", "Computer Science"):
        try:
            page.select_option("select#pg", label=label)
            break
        except Exception:  # noqa: BLE001
            continue
    page.wait_for_timeout(2200)
    cam.pause(1.4)

    cell = page.locator("td.cell-open, td button, .grid td").filter(has_text="H").first
    if cell.count():
        box = cell.bounding_box()
        if box:
            cam.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            cam.ripple(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            cell.click()
            page.wait_for_timeout(1400)
    panel = page.locator(".side-sheet, .panel, aside").first
    if panel.count() and panel.bounding_box():
        cam.zoom_on(panel.bounding_box(), seconds=5.0, scale=1.2, pad=12)
    else:
        cam.pause(5.0)
    page.keyboard.press("Escape")
    page.wait_for_timeout(900)

    tab = page.get_by_role("tab", name="Export")
    if not tab.count():
        tab = page.get_by_role("button", name="Export")
    if tab.count():
        cam.click("button:has-text('Export'), [role=tab]:has-text('Export')")
        page.wait_for_timeout(1200)
    cam.pause(2.2)
    cam.stop()


def scene15(cam) -> None:
    """What the project team needs to decide whether this is ready for a pilot."""
    page = cam.page
    # Off camera: whatever role we were last in, become the project team.
    page.goto(SITE, wait_until="networkidle")
    page.wait_for_timeout(1200)
    if page.locator("select#role-switch").count():
        page.select_option("select#role-switch", label="Project team")
    else:
        page.get_by_role("button", name="Sign out").first.click()
        page.wait_for_selector("text=Who are you looking at this as?", timeout=20000)
        page.get_by_role("button", name="Project team", exact=False).first.click()
    page.wait_for_selector("text=Welcome back", timeout=30000)
    # The project team owns no courses of its own, so its dashboard is empty.
    # Start where there is something to look at, and open the menu from there.
    page.goto(SITE + "reports", wait_until="networkidle")
    page.wait_for_timeout(2600)

    cam.start(15, "Project team")
    cam.pause(0.6)
    cam.click(".profile button")
    page.wait_for_timeout(700)
    cam.pause(0.6)
    cam.click("a:has-text('Project team: metrics')")
    page.wait_for_timeout(3000)
    cam.pause(1.0)

    gate = page.locator("text=/Gate 2/").first
    if gate.count() and gate.bounding_box():
        box = gate.bounding_box()
        cam.zoom_on({"x": box["x"], "y": box["y"] - 10,
                     "width": max(box["width"], 820), "height": 130},
                    seconds=4.5, scale=1.4)
    else:
        cam.pause(4.5)
    cam.scroll(900, seconds=5.0)
    cam.pause(1.4)
    cam.stop()


SCENES = {
    4: scene04, 5: scene05, 6: scene06, 7: scene07, 8: (scene08a, scene08b),
    9: scene09, 10: scene10, 11: scene11, 12: scene12, 13: scene13,
    14: scene14, 15: scene15,
}


def main(argv: list[str]) -> int:
    wanted = [int(a) for a in argv] or sorted(SCENES)
    if not SYLLABUS.exists() or not any(NOTES_DIR.glob("*.txt")):
        raise SystemExit("The recording files are missing. Run prepare.py first.")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=[
            "--force-color-profile=srgb", "--font-render-hinting=none",
            "--disable-features=PaintHolding",
        ])
        context = browser.new_context(
            viewport={"width": VIEW_W, "height": VIEW_H},
            device_scale_factor=2, accept_downloads=True)
        page = context.new_page()
        page.set_default_timeout(60000)
        # Confirming the syllabus asks through the browser's own confirm box.
        # Playwright dismisses those unless told otherwise, which would make
        # the click in scene 8 do nothing at all.
        page.on("dialog", lambda d: d.accept())

        enter(page, "Teacher")
        cam = Camera(page)
        for number in wanted:
            fn = SCENES[number]
            for part in (fn if isinstance(fn, tuple) else (fn,)):
                part(cam)
        print("\nmanifest:", cam.save(), flush=True)
        context.close()
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
