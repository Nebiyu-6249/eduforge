# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48", "pymupdf", "imageio-ffmpeg", "pillow", "httpx"]
# ///
"""Record the CENG 411 demo video of EduForge.

    uv run demo/record_demo.py                 # clean stack, record, edit -> demo/eduforge-demo-ceng411.mp4
    uv run demo/record_demo.py --rebuild       # re-edit the last recording without recording again

What it does:
1. Starts a clean local EduForge: a fresh SQLite database in demo/run/, open access (no
   sign-in), marking on with an identity key, the mock Blackboard, and the real model from
   backend/.env (it stops if LLM_PROVIDER/LLM_MODEL/LLM_API_KEY are missing).
2. Drives the app in Chromium with real clicks, capturing the page with the DevTools
   screencast (sharper than Playwright's recordVideo), and draws a visible mouse pointer.
3. Writes the synthetic class files fixtures/demo/ceng411_roster_15.csv and
   fixtures/demo/ceng411_quiz1_answers.csv from the quiz the model actually wrote.
4. Edits the footage with ffmpeg: title cards, waits cut or sped up (marked "sped up"),
   1920x1080, 30 fps, H.264, no audio.

Nothing is faked: every screen is the running app; only waiting time is shortened.
Steps that are not interesting on screen (settling the last checks, confirming the
remaining marks) are done through the same API the page uses, and cut from the video.
"""

from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import os
import random
import shutil
import signal
import subprocess
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"
RUN = DEMO / "run"
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
SYLLABUS = ROOT / "fixtures" / "syllabi" / "CENG 411_Software Engoneering_NEW.docx"
ROSTER_CSV = ROOT / "fixtures" / "demo" / "ceng411_roster_15.csv"
ANSWERS_CSV = ROOT / "fixtures" / "demo" / "ceng411_quiz1_answers.csv"
OUT = DEMO / "eduforge-demo-ceng411.mp4"

BP, FP = 8031, 5193
API = f"http://localhost:{BP}"
UI = f"http://localhost:{FP}"
VIEW_W, VIEW_H = 1600, 900          # browser viewport; scaled to 1920x1080 in the edit
W, H, FPS = 1920, 1080, 30
CRIMSON, CHARCOAL = (165, 28, 48), (26, 26, 26)
MAX_HOLD = 2.2                      # longest a completely still screen is held in the edit

ISSUES: list[str] = []              # what misbehaved while recording, for the closing card/summary


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# --------------------------------------------------------------------------- stack
def env_file() -> dict[str, str]:
    out = {}
    for line in (BACKEND / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def venv_bin(name: str) -> str:
    for p in (BACKEND / ".venv" / "Scripts" / f"{name}.exe", BACKEND / ".venv" / "bin" / name):
        if p.exists():
            return str(p)
    raise SystemExit(f"backend/.venv has no {name}; set up the backend first (README).")


class Stack:
    def __init__(self):
        self.procs: list[subprocess.Popen] = []

    def start(self):
        e = env_file()
        missing = [k for k in ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY") if not e.get(k) or e.get(k) == "none"]
        if missing:
            raise SystemExit(f"backend/.env is missing {', '.join(missing)}: the demo needs the real model. Stopping.")
        RUN.mkdir(parents=True, exist_ok=True)
        for child in RUN.iterdir():  # empty it (the folder itself may be held open by an editor)
            shutil.rmtree(child) if child.is_dir() else child.unlink()
        db = (RUN / "eduforge.db").as_posix()
        env = {**os.environ,
               "DATABASE_URL": f"sqlite:///{db}", "STORAGE_DIR": (RUN / "storage").as_posix(),
               "AUTH_MODE": "open", "GRADING_ENABLED": "true", "GRADING_LLM_APPROVED": "true",
               "IDENTITY_KEY": e.get("IDENTITY_KEY") or _fernet_key(), "LMS_MODE": "mock",
               "SANDBOX_MODE": "subprocess", "WORKER_MODE": "inline",
               "CORS_ORIGINS": json.dumps([UI]), "FRONTEND_URL": UI,
               "BLACKBOARD_REDIRECT_URI": f"{API}/api/lms/callback", "PYTHONIOENCODING": "utf-8"}
        subprocess.run([venv_bin("alembic"), "upgrade", "head"], cwd=BACKEND, env=env, check=True,
                       stdout=subprocess.DEVNULL)
        be_log = open(RUN / "backend.log", "w", encoding="utf-8")
        self.procs.append(subprocess.Popen([venv_bin("uvicorn"), "app.main:app", "--port", str(BP)],
                                           cwd=BACKEND, env=env, stdout=be_log, stderr=subprocess.STDOUT))
        fe_log = open(RUN / "frontend.log", "w", encoding="utf-8")
        npx = shutil.which("npx") or "npx"
        self.procs.append(subprocess.Popen([npx, "vite", "--port", str(FP), "--strictPort"], cwd=FRONTEND,
                                           env={**env, "VITE_API_URL": API}, stdout=fe_log,
                                           stderr=subprocess.STDOUT))
        for url in (f"{API}/api/health", UI):
            for _ in range(120):
                try:
                    if httpx.get(url, timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            else:
                raise SystemExit(f"{url} did not come up; see demo/run/*.log")
        log("stack up:", API, UI, "model:", e["LLM_PROVIDER"], e["LLM_MODEL"])

    def stop(self):
        for p in self.procs:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                p.send_signal(signal.SIGTERM)
        if os.name == "nt":  # npx can leave node behind: stop whatever still listens on our ports
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[3] == "LISTENING" and parts[1].endswith((f":{BP}", f":{FP}")):
                    subprocess.run(["taskkill", "/T", "/F", "/PID", parts[4]], capture_output=True)


def _fernet_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


# --------------------------------------------------------------------------- recorder
CURSOR_JS = r"""
(() => {
  if (window.__cursorInstalled) return; window.__cursorInstalled = true;
  const svg = '<svg width="28" height="28" viewBox="0 0 24 24"><path d="M4 2.5l6.5 18 2.6-7.4 7.4-2.6z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  let x = -60, y = -60;
  function el() {
    let c = document.getElementById('__cur');
    if (!c && document.body) {
      c = document.createElement('div'); c.id = '__cur'; c.setAttribute('popover', 'manual');
      c.innerHTML = svg;
      c.style.cssText = 'position:fixed;inset:auto;left:0;top:0;margin:0;padding:0;border:0;background:transparent;overflow:visible;width:28px;height:28px;pointer-events:none;z-index:2147483647;';
      document.body.appendChild(c);
      try { c.showPopover(); } catch (e) {}
    }
    return c;
  }
  function place() {
    const c = el(); if (!c) return;
    c.style.transform = `translate(${x - 3}px, ${y - 2}px)`;
    if (document.querySelector('dialog[open]')) { try { c.hidePopover(); c.showPopover(); } catch (e) {} }
  }
  document.addEventListener('mousemove', (e) => { x = e.clientX; y = e.clientY; place(); }, true);
  document.addEventListener('mousedown', (e) => {
    const r = document.createElement('div'); r.setAttribute('popover', 'manual');
    r.style.cssText = `position:fixed;inset:auto;left:${e.clientX - 18}px;top:${e.clientY - 18}px;margin:0;padding:0;width:36px;height:36px;border-radius:50%;border:3px solid rgba(165,28,48,.85);background:rgba(165,28,48,.15);pointer-events:none;transition:transform .45s ease-out, opacity .45s ease-out;`;
    document.body.appendChild(r); try { r.showPopover(); } catch (err) {}
    requestAnimationFrame(() => { r.style.transform = 'scale(1.7)'; r.style.opacity = '0'; });
    setTimeout(() => r.remove(), 600); place();
  }, true);
  const watch = () => document.documentElement && new MutationObserver(() => { if (!document.getElementById('__cur')) place(); })
    .observe(document.documentElement, { childList: true, subtree: true });
  if (document.documentElement) watch(); else document.addEventListener('readystatechange', watch, { once: true });
})();
"""


@dataclass
class Seg:
    kind: str                     # normal | fast | cut | card
    start: float
    end: float = 0.0
    speed: float = 1.0
    label: str | None = None
    section: str = ""
    card: Path | None = None      # for kind == card
    dur: float = 0.0


@dataclass
class Rec:
    page: object
    cdp: object
    frames_dir: Path
    frames: list[tuple[float, str]] = field(default_factory=list)
    segs: list[Seg] = field(default_factory=list)
    section: str = ""
    live: bool = False
    mx: float = VIEW_W / 2
    my: float = VIEW_H / 2

    # -- capture
    def on_frame(self, ev):
        try:
            self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        except Exception:
            pass
        t = ev.get("metadata", {}).get("timestamp") or time.time()
        p = self.frames_dir / f"f{len(self.frames):06d}.jpg"
        p.write_bytes(base64.b64decode(ev["data"]))
        self.frames.append((t, str(p)))

    def capture(self, on: bool):
        if on and not self.live:
            self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 90,
                                                   "maxWidth": VIEW_W, "maxHeight": VIEW_H})
        elif not on and self.live:
            self.cdp.send("Page.stopScreencast")
        self.live = on

    # -- editing marks
    def seg(self, kind="normal", speed=1.0, label=None):
        now = time.time()
        if self.segs and not self.segs[-1].end:
            self.segs[-1].end = now
        self.segs.append(Seg(kind, now, speed=speed, label=label, section=self.section))
        if kind == "cut":
            self.capture(False)
        else:
            self.capture(True)
            self.page.wait_for_timeout(120)

    def card(self, path: Path, dur: float, section: str):
        now = time.time()
        if self.segs and not self.segs[-1].end:
            self.segs[-1].end = now
        self.segs.append(Seg("card", now, now, card=path, dur=dur, section=section))

    def close(self):
        if self.segs and not self.segs[-1].end:
            self.segs[-1].end = time.time()
        self.capture(False)

    # -- acting like a person
    def wait(self, ms: int):
        self.page.wait_for_timeout(ms)

    def move_to(self, locator, dx=0.0, dy=0.0):
        locator.scroll_into_view_if_needed(timeout=15000)
        box = locator.bounding_box(timeout=15000)
        if not box:
            return
        x = box["x"] + box["width"] / 2 + dx
        y = box["y"] + box["height"] / 2 + dy
        dist = ((x - self.mx) ** 2 + (y - self.my) ** 2) ** 0.5
        steps = max(8, min(40, int(dist / 22)))
        self.page.mouse.move(x, y, steps=steps)
        self.mx, self.my = x, y
        self.wait(180)

    def click(self, locator, pause=350, **kw):
        self.move_to(locator)
        locator.click(**kw)
        self.wait(pause)

    def type(self, locator, text: str, delay=35):
        self.click(locator)
        locator.press_sequentially(text, delay=delay)
        self.wait(250)

    def nudge(self):
        self.page.mouse.move(self.mx + 1, self.my, steps=2)

    def scroll(self, dy: int, steps=12):
        for _ in range(steps):
            self.page.mouse.wheel(0, dy / steps)
            self.wait(35)
        self.wait(250)


# --------------------------------------------------------------------------- title cards
def font(size: int, bold=False):
    for name in (("segoeuib.ttf", "arialbd.ttf") if bold else ("segoeui.ttf", "arial.ttf")):
        p = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def card_image(path: Path, lines: list[tuple[str, int, bool]], bg=CRIMSON, align="center", gap=24):
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    blocks = [(t, font(s, b)) for t, s, b in lines]
    heights = [d.textbbox((0, 0), t or " ", font=f)[3] for t, f in blocks]
    y = (H - sum(heights) - gap * (len(blocks) - 1)) / 2
    for (t, f), h in zip(blocks, heights):
        w = d.textbbox((0, 0), t, font=f)[2]
        x = (W - w) / 2 if align == "center" else 170
        d.text((x, y), t, font=f, fill=(255, 255, 255))
        y += h + gap
    im.save(path)
    return path


def section_card(n: int, text: str) -> Path:
    return card_image(RUN / "cards" / f"s{n}.png", [(text, 64, True)], bg=CRIMSON if n % 2 else CHARCOAL)


# --------------------------------------------------------------------------- documents on screen
def pdf_pages_png(pdf: Path, out_prefix: Path, pages=1, zoom=1.6) -> list[Path]:
    import fitz
    out = []
    with fitz.open(pdf) as doc:
        for i in range(min(pages, len(doc))):
            pix = doc[i].get_pixmap(matrix=fitz.Matrix(zoom, zoom))
            p = out_prefix.with_name(f"{out_prefix.name}_{i + 1}.png")
            pix.save(p)
            out.append(p)
    return out


def viewer_page(path: Path, title: str, panels: list[tuple[str, str]]):
    """A plain local page showing downloaded files side by side (the browser here has no PDF viewer)."""
    cells = "".join(
        f'<figure><figcaption>{cap}</figcaption><div class="sheet">{body}</div></figure>' for cap, body in panels)
    path.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><title>{title}</title><style>
      body{{margin:0;background:#525659;font-family:Segoe UI,Arial,sans-serif;}}
      header{{background:#323639;color:#fff;padding:12px 24px;font-size:16px}}
      main{{display:flex;gap:28px;justify-content:center;padding:22px;align-items:flex-start}}
      figure{{margin:0;flex:1;max-width:740px}} figcaption{{color:#fff;font-size:15px;margin-bottom:8px}}
      .sheet{{background:#fff;box-shadow:0 4px 18px rgba(0,0,0,.4);max-height:760px;overflow:hidden}}
      .sheet img{{width:100%;display:block}}
      table{{border-collapse:collapse;font-size:13px;width:100%}} td,th{{border:1px solid #ccc;padding:5px 8px;text-align:left}}
      th{{background:#f2f2f2}}
    </style></head><body><header>{title}</header><main>{cells}</main></body></html>""", encoding="utf-8")
    return path


def img_tag(p: Path) -> str:
    return f'<img src="{p.resolve().as_uri()}">'


def csv_table(text: str, max_rows=16) -> str:
    rows = list(csv.reader(io.StringIO(text)))
    head, body = rows[0], rows[1:max_rows + 1]
    h = "".join(f"<th>{c}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in body)
    return f'<div style="padding:12px"><table><tr>{h}</tr>{b}</table></div>'


# --------------------------------------------------------------------------- class files
FIRST = ["Lina", "Omar", "Sara", "Yousef", "Huda", "Rami", "Mariam", "Tariq", "Noor", "Karim",
         "Aya", "Fadi", "Reem", "Ziad", "Dana"]
LAST = ["Example", "Sampleton", "Placeholder", "Testwell", "Mockley", "Demoir", "Fictus", "Dummyan",
        "Madeup", "Inventa", "Pretendo", "Notreal", "Specimen", "Exempla", "Prototypa"]


def write_roster() -> list[dict]:
    rows = [{"Student ID": f"D2026{i + 1:03d}", "Name": f"{FIRST[i]} {LAST[i]}",
             "Email": f"{FIRST[i].lower()}.{LAST[i].lower()}@example.edu"} for i in range(15)]
    ROSTER_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(ROSTER_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["Student ID", "Name", "Email"])
        w.writeheader()
        w.writerows(rows)
    return rows


LETTERS = "ABCDE"


def write_answers(api: httpx.Client, form_id: int, roster: list[dict]) -> dict:
    """Answers that match the questions the model wrote for this quiz, with a realistic spread."""
    form = api.get(f"/api/forms/{form_id}").json()
    items = sorted(form["items"], key=lambda x: x["position"])
    qs = []
    for fi in items:
        it = api.get(f"/api/drafts/{fi['item_id']}").json()
        key = it.get("answer_key") or {}
        q = {"pos": fi["position"], "type": it["type"]}
        if it["type"] == "mcq":
            order = fi.get("option_order") or [o["label"] for o in it["body"]["options"]]
            q["right"] = LETTERS[order.index(key["correct"])]
            wrong = [lb for lb in order if lb != key["correct"]]
            # the most tempting wrong option: the one the key explains first (the closest distractor)
            explained = [lb for lb in (key.get("why_others_wrong") or {}) if lb in wrong]
            tempt = (explained or wrong)[0]
            q["tempt"] = LETTERS[order.index(tempt)]
            q["others"] = [LETTERS[order.index(lb)] for lb in wrong if lb != tempt]
        else:
            q["model"] = (key.get("model_answer") or "").strip()
            q["points"] = [p.strip().rstrip(".") for p in key.get("key_points") or [] if p.strip()]
        qs.append(q)

    rnd = random.Random(411)
    # 3 strong, 8 average, 4 weak
    profile = ["strong"] * 3 + ["average"] * 8 + ["weak"] * 4
    rows = []
    sa_seen = 0
    plan = {"identical": [], "named": None, "blank": None, "excellent": None}
    for i, st in enumerate(roster):
        kind = profile[i]
        row = {"Student ID": st["Student ID"]}
        for q in qs:
            col = f"Q{q['pos']}"
            if q["type"] == "mcq":
                p_right = {"strong": 0.95, "average": 0.6, "weak": 0.25}[kind]
                if rnd.random() < p_right:
                    row[col] = q["right"]
                else:
                    row[col] = q["tempt"] if rnd.random() < 0.75 or not q["others"] else rnd.choice(q["others"])
                continue
            sa_seen += 1
            pts = q["points"] or [q["model"]]
            if kind == "strong":
                row[col] = q["model"]
                plan["excellent"] = plan["excellent"] or st["Student ID"]
            elif kind == "average":
                row[col] = f"{pts[0][0].upper()}{pts[0][1:]}." + (f" Also, {pts[1][0].lower()}{pts[1][1:]}."
                                                                  if len(pts) > 1 and i % 2 else "")
            else:
                row[col] = ("" if i == 14 and q["pos"] == qs[-1]["pos"] else
                            "I think this is about making the code run faster on better computers.")
        rows.append(row)

    sa_cols = [f"Q{q['pos']}" for q in qs if q["type"] != "mcq"]
    if sa_cols:
        c = sa_cols[0]
        # two identical answers from different students (average 4 and 7)
        rows[7][c] = rows[4][c]
        plan["identical"] = [rows[4]["Student ID"], rows[7]["Student ID"]]
        # one answer carrying the student's own name and a phone number
        s = roster[9]
        rows[9][c] = f"{rows[9][c]} Written by {s['Name']}, call me on 050 123 4567 if anything is unclear."
        plan["named"] = s["Student ID"]
        plan["blank"] = rows[14]["Student ID"]
    with open(ANSWERS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["Student ID"] + [f"Q{q['pos']}" for q in qs])
        w.writeheader()
        w.writerows(rows)
    plan["questions"] = qs
    return plan


def sample_notes_pdf(path: Path):
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    text = (
        "SAMPLE MATERIAL - written for the EduForge demo, not official course notes\n\n"
        "CENG 411 Software Engineering - Week 3: Software lifecycle models\n\n"
        "A software process is a structured set of activities: specification, design and "
        "implementation, validation, and evolution.\n\n"
        "Waterfall: separate phases in sequence; each phase is signed off before the next starts. "
        "Suits stable requirements; changes late in the project are expensive.\n\n"
        "Incremental development: the system is built in increments, each adding functionality. "
        "Customers see working software early and give feedback; structure can degrade without refactoring.\n\n"
        "Spiral model (Boehm): each loop plans, analyses risk, builds and evaluates. Risk analysis drives "
        "the next loop, which suits large projects with high uncertainty.\n\n"
        "Agile methods (e.g. Scrum): short iterations (sprints), a product backlog, daily stand-ups, "
        "and a reviewed increment at the end of every sprint. Plan-driven and agile approaches are often mixed.\n\n"
        "Choosing a model: consider how stable the requirements are, the cost of failure, the size of "
        "the team, and how often the customer can be involved."
    )
    page.insert_textbox(fitz.Rect(56, 56, 540, 790), text, fontsize=11.5, fontname="helv")
    doc.save(path)


# --------------------------------------------------------------------------- the story
def wait_job_done(api: httpx.Client, pred, timeout=900, every=2.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = pred()
        if r:
            return r
        time.sleep(every)
    return None


def record(args):
    from playwright.sync_api import sync_playwright

    api = httpx.Client(base_url=API, timeout=300)
    (RUN / "frames").mkdir(parents=True, exist_ok=True)
    (RUN / "cards").mkdir(parents=True, exist_ok=True)
    (RUN / "downloads").mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        launch = {"executable_path": args.chrome} if args.chrome else {}
        browser = p.chromium.launch(**launch)
        ctx = browser.new_context(viewport={"width": VIEW_W, "height": VIEW_H}, accept_downloads=True)
        ctx.add_init_script(CURSOR_JS)
        page = ctx.new_page()
        page.on("dialog", lambda d: d.accept())
        page.on("pageerror", lambda e: f"page error: {e}" in ISSUES or ISSUES.append(f"page error: {e}"))
        cdp = ctx.new_cdp_session(page)
        rec = Rec(page, cdp, RUN / "frames")
        cdp.on("Page.screencastFrame", rec.on_frame)
        try:
            story(rec, page, api)
        finally:
            rec.close()
            (RUN / "edit.json").write_text(json.dumps({
                "frames": rec.frames,
                "segs": [{**s.__dict__, "card": str(s.card) if s.card else None} for s in rec.segs],
                "issues": ISSUES}, indent=1), encoding="utf-8")
            browser.close()


def story(rec: Rec, page, api: httpx.Client):
    loc = page.locator
    start = time.time()

    def section(n, title, text):
        rec.section = title
        rec.card(section_card(n, text), 2.4, title)
        log(f"[{time.time() - start:5.0f}s] section {n}: {text}")

    # opening card
    card_image(RUN / "cards" / "open.png",
               [("EduForge — AI Teaching Resource & Assessment Support Tool", 60, True),
                ("CENG 411 Software Engineering · Fall 2026", 40, False)], bg=CRIMSON)
    rec.card(RUN / "cards" / "open.png", 4.5, "opening")

    # 1. Dashboard ------------------------------------------------------------
    page.goto(UI + "/")
    loc("text=Welcome back").wait_for(timeout=60000)
    section(1, "Dashboard", "1. The dashboard: where every course starts")
    rec.seg()
    rec.nudge()
    rec.wait(900)
    for name in ("My courses", "All questions", "Marking (all courses)", "Reports"):
        rec.move_to(loc("nav.sidebar a", has_text=name).first)
        rec.wait(150)
    rec.type(loc("input[placeholder^='Search']").first, "software", delay=60)
    rec.wait(900)
    page.keyboard.press("Escape")
    rec.click(loc("button[aria-label^='Work in progress']"), pause=1400)
    page.keyboard.press("Escape")
    rec.click(loc("button[aria-label*='otification']").first, pause=1300)
    page.keyboard.press("Escape")
    rec.wait(500)

    # 2. Upload ---------------------------------------------------------------
    section(2, "Upload", "2. Upload a syllabus and see what doesn't add up")
    rec.seg()
    rec.click(loc("a.btn", has_text="Upload a syllabus").first, pause=1200)
    loc("h1", has_text="My courses").wait_for(timeout=30000)
    up = loc("button", has_text="Upload a syllabus").first
    rec.move_to(up)
    with page.expect_file_chooser() as fc:
        up.click()
    fc.value.set_files(str(SYLLABUS))
    rec.wait(800)
    rec.seg("fast", speed=3, label="sped up")
    loc("table.list tr", has_text="CENG 411").first.wait_for(timeout=120000)
    rec.seg()
    rec.wait(1200)
    rec.click(loc("table.list tr", has_text="CENG 411").first, pause=1500)
    loc("text=Things to check").first.wait_for(timeout=30000)
    rec.move_to(loc("text=What EduForge read").first)
    rec.wait(1600)
    rec.move_to(loc(".flag-card, article, div", has_text="two different weights").last)
    rec.wait(1800)
    rec.scroll(520, steps=14)
    rec.wait(1600)
    rec.scroll(-520, steps=10)
    cv_id = int(page.url.rstrip("/").split("/v/")[1].split("/")[0])

    # 3. Fix and confirm ------------------------------------------------------
    section(3, "Fix", "3. Fix what doesn't add up, then confirm")
    rec.seg()
    card = loc("div, article", has_text="two different weights").filter(has=loc("button:text-is('Fix')")).last
    rec.click(card.locator("button:text-is('Fix')").first, pause=900)
    rec.click(loc("dialog[open] label, dialog[open] .choice", has_text="Use 25% everywhere").first, pause=500)
    rec.click(loc("dialog[open] button:text-is('Save')").first, pause=1400)
    # IBM Certification: put it in the weekly plan
    card = loc("div, article", has_text="IBM Certification is in the weight table").filter(
        has=loc("button:text-is('Fix')")).last
    rec.click(card.locator("button:text-is('Fix')").first, pause=1200)
    rec.click(loc("dialog[open] button", has_text="Add it to another week").first, pause=500)
    sel = loc("dialog[open] select[id^='ad-w-']").last
    rec.move_to(sel)
    sel.select_option(index=12)
    rec.wait(400)
    rec.type(loc("dialog[open] input[id^='ad-p-']").last, "10")
    rec.click(loc("dialog[open] button", has_text="Copy these outcomes to the weekly plan").first, pause=500)
    rec.click(loc("dialog[open] button", has_text="Save changes").first, pause=1500)
    # Homework: keep as it is, with a reason
    nav_overview(rec, page)
    card = loc("div, article", has_text="HW #1 in week 3").filter(has=loc("button:text-is('Keep as it is')")).last
    rec.click(card.locator("button:text-is('Keep as it is')").first, pause=700)
    rec.type(loc("dialog[open] textarea").first, "Homework is marked inside Other Activities (10%), as the department agreed.", delay=18)
    rec.click(loc("dialog[open] button", has_text="Keep as it is").last, pause=1300)
    # the plain-English edit log
    rec.click(loc("nav a", has_text="Syllabus").first, pause=900)
    rec.click(loc("nav.tabs >> text=Changes you made").first, pause=2800)
    # settle the rest off camera, then confirm
    rec.seg("cut")
    v = api.get(f"/api/course-versions/{cv_id}").json()
    for f in v["flags"]:
        if f["status"] == "open" and f["severity"] != "info":
            api.post(f"/api/course-versions/{cv_id}/flags/{f['id']}/resolve",
                     json={"action": "accept", "note": "Checked against the department's copy."})
    page.goto(f"{UI}/v/{cv_id}")
    loc("button", has_text="Confirm syllabus for this term").first.wait_for(timeout=30000)
    rec.seg()
    rec.nudge()
    rec.wait(600)
    rec.click(loc("button", has_text="Confirm syllabus for this term").first, pause=1800)
    loc("a", has_text="Create a quiz or exam").first.wait_for(timeout=30000)
    rec.wait(1200)

    # 4. Slides ---------------------------------------------------------------
    section(4, "Slides", "4. Add your own slides and notes")
    notes = RUN / "CENG411_week3_lifecycle_models_SAMPLE.pdf"
    sample_notes_pdf(notes)
    rec.seg()
    rec.click(loc("nav a", has_text="Slides and materials").first, pause=900)
    rec.move_to(loc("#m-kind"))
    loc("#m-kind").select_option("notes")
    rec.move_to(loc("#m-week"))
    loc("#m-week").select_option("3")
    rec.wait(300)
    rec.move_to(loc("button", has_text="Choose files").first)
    with page.expect_file_chooser() as fc:
        loc("button", has_text="Choose files").first.click()
    fc.value.set_files(str(notes))
    rec.wait(600)
    rec.seg("fast", speed=3, label="sped up")
    loc("table.grid tr", has_text="CENG411_week3").locator(".pill", has_text="Ready").first.wait_for(timeout=180000)
    rec.seg()
    rec.move_to(loc("table.grid tr", has_text="CENG411_week3").locator(".pill").first)
    rec.wait(1800)

    # 5. Quiz -----------------------------------------------------------------
    section(5, "Quiz", "5. Create a quiz: the AI writes it, you check it")
    rec.seg()
    rec.click(loc("nav a", has_text="Quizzes and exams").first, pause=900)
    rec.click(loc("a", has_text="New quiz or exam").first, pause=900)
    rec.click(loc("button.pick", has_text="HW #1").first, pause=700)
    rec.click(loc("button", has_text="Continue").first, force=True, pause=1500)
    rec.click(loc("button", has_text="Continue").first, force=True, pause=900)
    set_count(rec, page, "Multiple-choice question", 3)
    set_count(rec, page, "Short-answer question", 2)
    rec.wait(900)
    rec.click(loc("button", has_text="Continue").first, force=True, pause=900)
    rec.click(loc("button", has_text="Create 5 questions").first, pause=500)
    page.wait_for_url("**/quiz/*", timeout=60000)
    loc("text=You can leave this page").wait_for(timeout=60000)
    rec.wait(1800)
    form_id = int(page.url.rstrip("/").split("/quiz/")[1])
    # leave, and come back through Work in progress
    rec.click(loc("nav.sidebar a", has_text="Dashboard").first, pause=1000)
    rec.click(loc("button[aria-label^='Work in progress']"), pause=1800)
    view = loc(".activity-pop button", has_text="View").first
    if view.count():
        rec.click(view, pause=1200)
    else:
        page.keyboard.press("Escape")
        page.goto(f"{UI}/v/{cv_id}/quiz/{form_id}")
    rec.seg("fast", speed=10, label="sped up")
    t0 = time.time()
    while time.time() - t0 < 25 and loc("text=You can leave this page").count():
        rec.wait(1000)
    rec.seg("cut")
    wait_job_done(api, lambda: api.get(f"/api/forms/{form_id}").json()["status"] != "writing", timeout=900)
    status = api.get(f"/api/forms/{form_id}").json()["status"]
    if status != "draft":
        ISSUES.append(f"quiz writing ended as '{status}'")
    rec.seg()
    loc(".qcard").first.wait_for(timeout=120000)
    rec.nudge()
    rec.wait(1500)
    rec.move_to(loc(".qcard .answer-note").first)
    rec.wait(1500)
    rec.scroll(450)
    rec.wait(1200)
    # a small edit to one question
    rec.click(loc(".qcard").nth(1).locator("button:text-is('Edit')"), pause=900)
    stem = loc("dialog[open] #q-stem")
    rec.click(stem)
    page.keyboard.press("End")
    stem.press_sequentially(" Choose the best answer.", delay=40)
    rec.wait(500)
    rec.click(loc("dialog[open] button:text-is('Save')"), pause=600)
    rec.seg("fast", speed=4, label="sped up")
    loc("dialog[open]").wait_for(state="detached", timeout=180000)
    rec.seg()
    rec.wait(1000)
    approve_all(rec, page, api, form_id)
    rec.click(loc("button", has_text="Approve this paper").first, pause=1600)
    loc("text=Question paper").first.wait_for(timeout=30000)
    # download the paper and the key
    files = {}
    for part, label in (("paper", "Question paper"), ("key", "Answer key")):
        btn = loc(".export-group", has_text=label).locator("button:text-is('PDF')")
        rec.move_to(btn)
        with page.expect_download() as dl:
            btn.click()
        target = RUN / "downloads" / f"{part}.pdf"
        dl.value.save_as(target)
        files[part] = target
        rec.wait(700)
    imgs = [pdf_pages_png(files[k], RUN / "downloads" / k)[0] for k in ("paper", "key")]
    viewer = viewer_page(RUN / "downloads" / "docs.html", "Downloaded: question_paper.pdf and answer_key.pdf",
                         [("question_paper.pdf (what students get)", img_tag(imgs[0])),
                          ("answer_key.pdf (for the teacher)", img_tag(imgs[1]))])
    page.goto(viewer.resolve().as_uri())
    rec.nudge()
    rec.wait(3200)

    # 6. Question bank ----------------------------------------------------------
    section(6, "Bank", "6. The question bank, grouped by quiz")
    rec.seg("cut")
    page.goto(f"{UI}/v/{cv_id}/questions")
    loc("details.bank-group").first.wait_for(timeout=30000)
    rec.seg()
    rec.nudge()
    rec.wait(800)
    rec.move_to(loc("details.bank-group summary").first)
    rec.wait(1600)
    rec.scroll(380)
    rec.wait(1400)

    # 7. Marking ----------------------------------------------------------------
    section(7, "Marking", "7. Marking a class (made-up students)")
    roster = write_roster()
    plan = write_answers(api, form_id, roster)
    log("answers plan:", {k: v for k, v in plan.items() if k != "questions"})
    rec.seg()
    rec.click(loc("nav a", has_text="Marking").last, pause=1200)
    loc("text=Add your students").first.wait_for(timeout=30000)
    rec.type(loc("#new-sec"), "Section 2 (demo)", delay=45)
    rec.click(loc("button:text-is('Add')").first, pause=1200)
    roster_in = loc("input[aria-label='Roster for Section 2 (demo)']")
    rec.move_to(roster_in)
    with page.expect_file_chooser() as fc:
        roster_in.click()
    fc.value.set_files(str(ROSTER_CSV))
    rec.wait(1500)
    sec = loc("#g-sec")
    if "Section 2" not in loc("#g-sec option:checked").inner_text():
        rec.move_to(sec)
        sec.select_option(label=loc("#g-sec option", has_text="Section 2").first.inner_text())
        rec.wait(600)
    if not loc("#g-subs").is_visible():
        rec.click(loc("summary", has_text="Add their answers").first, pause=600)
    rec.move_to(loc("#g-subs"))
    with page.expect_file_chooser() as fc:
        loc("#g-subs").click()
    fc.value.set_files(str(ANSWERS_CSV))
    rec.wait(2200)
    sugg = loc("button", has_text="Suggest marks")
    if sugg.count() and sugg.first.is_visible():
        rec.click(sugg.first, pause=800)
    rec.seg("fast", speed=8, label="sped up")
    t0 = time.time()
    while time.time() - t0 < 20 and loc("text=Working out the suggested marks").count():
        rec.wait(1000)
    rec.seg("cut")
    sec_id = int(loc("#g-sec").input_value())
    wait_job_done(api, lambda: not api.get("/api/jobs?active=1").json(), timeout=1200)
    rec.seg()
    rec.wait(1500)
    loc("table.grid th button.link").first.wait_for(timeout=60000)
    rec.nudge()
    rec.move_to(loc("table.grid tbody td.c").first)
    rec.wait(1800)
    grid = api.get(f"/api/grading/forms/{form_id}/sections/{sec_id}/grid").json()
    pseudo = {r["submission_id"]: r["pseudonym"] for r in grid["rows"]}
    subs = {s_id: api.get(f"/api/grading/submissions/{s_id}").json() for s_id in pseudo}
    sa_item = next((q for q in grid["items"] if q["type"] != "mcq"), None)
    # a strong short answer, with its quoted evidence and feedback draft
    strong = pick_sub(subs, sa_item, lambda s: (s["score"] or {}).get("criteria") and any(
        c.get("evidence") for c in s["score"]["criteria"]))
    if strong:
        rec.click(loc("table.grid th button.link", has_text=pseudo[strong]).first, pause=1200)
        ans = loc(".answer").filter(has_text=f"Question {sa_item['position']}").first
        rec.move_to(ans.locator("li").first)
        rec.wait(2600)
        fb = ans.locator(".fb").first
        if fb.count():
            rec.move_to(fb)
            rec.wait(2000)
    else:
        ISSUES.append("no short-answer suggestion came back with quoted evidence")
    # anonymisation: the answer that carried a name and a phone number
    named = next((sid for sid, s in subs.items() if s["redactions"]), None)
    if named:
        rec.scroll(-2000, steps=6)
        rec.click(loc("table.grid th button.link", has_text=pseudo[named]).first, pause=1200)
        rec.move_to(loc(".card h3", has_text=pseudo[named]).first)
        rec.wait(1200)
        rec.move_to(loc(".answer pre", has_text="[").first)
        rec.wait(2200)
    else:
        ISSUES.append("the answer with a name and phone number showed no redaction")
    # change one mark with a reason: the second of the two identical answers
    twin = identical_twin(subs, sa_item)
    target = twin or strong
    if target and sa_item:
        rec.scroll(-2000, steps=6)
        rec.click(loc("table.grid th button.link", has_text=pseudo[target]).first, pause=1200)
        ans = loc(".answer").filter(has_text=f"Question {sa_item['position']}").first
        s = next(a for a in subs[target]["answers"] if a["item_id"] == sa_item["item_id"])["score"]
        cur = s.get("suggested") or 0
        new = max(0.0, cur - 1) if cur >= 1 else min(s["max"], cur + 1)
        box = ans.locator("input[type=number]").first
        rec.click(box)
        box.fill("")
        box.press_sequentially(f"{new:g}", delay=60)
        rec.type(ans.locator("input[aria-label^='Reason']").first, "Misses the second key point.", delay=25)
        rec.click(ans.locator("button.primary").first, pause=1600)
    # confirm every multiple-choice mark from the key in one press
    rec.scroll(-2000, steps=6)
    key_btn = loc("button", has_text="marks from the answer key").first
    if key_btn.count():
        rec.click(key_btn, pause=1800)
    else:
        ISSUES.append("no 'Confirm the marks from the answer key' button")
    # confirm the rest and approve the feedback drafts off camera
    rec.seg("cut")
    confirm_rest(api, form_id, sec_id)
    page.goto(f"{UI}/v/{cv_id}/grading")
    loc("text=Release the marks").first.wait_for(timeout=30000)
    if loc("#g-sec option:checked").inner_text().find("Section 2") < 0:
        loc("#g-sec").select_option(str(sec_id))
    loc("table.grid th button.link").first.wait_for(timeout=60000)
    rec.wait(1500)
    rec.seg()
    rec.nudge()
    rec.wait(800)
    outl = loc("strong", has_text="Similar answers with different marks")
    if outl.count():
        rec.move_to(outl.first)
        rec.wait(2200)
    else:
        ISSUES.append("the consistency check did not list the identical answers")
    # grading scale, then release
    step4 = loc("details.step-card", has_text="Step 4").first
    if step4.get_attribute("open") is None:
        ISSUES.append("Marking: with every mark confirmed, step 4 'Release the marks' stayed folded until opened "
                      "by hand (the not-yet-confirmed grading scale counts as a blocker)")
        rec.click(step4.locator("summary").first, pause=900)
    scale = loc("details.scale-box")
    if scale.count():
        if scale.first.get_attribute("open") is None:
            rec.click(scale.locator("summary").first, pause=600)
        rec.move_to(scale.locator("table").first)
        rec.wait(1400)
        btn = scale.locator("button", has_text="Confirm the scale")
        rec.click(btn.first, pause=1200)
    rel = loc("button", has_text="Release the marks").first
    rec.move_to(rel)
    if rel.get_attribute("aria-disabled") == "true":
        # Shown as it happens: the page still counts the scale as unconfirmed until it reloads.
        rel.click(force=True)
        rec.wait(2600)
        ISSUES.append("Marking: right after 'Confirm the scale', 'Release the marks' still said the scale needed "
                      "confirming; it worked after reloading the page")
        rec.seg("cut")
        page.reload()
        loc("#g-sec option", has_text="Section 2").first.wait_for(state="attached", timeout=60000)
        if "Section 2" not in loc("#g-sec option:checked").inner_text():
            loc("#g-sec").select_option(str(sec_id))
        rel = loc("button", has_text="Release the marks").first
        rel.wait_for(timeout=60000)
        rel.scroll_into_view_if_needed()
        page.wait_for_timeout(800)
        rec.seg()
        rec.nudge()
        rec.move_to(rel)
    zpath = RUN / "downloads" / "grades.zip"
    try:
        with page.expect_download(timeout=60000) as dl:
            rel.click(force=True)
        dl.value.save_as(zpath)
    except Exception as e:  # keep going: show what the page says
        ISSUES.append(f"release did not download a file: {str(e).splitlines()[0]}")
    rec.wait(1800)
    if zpath.exists():
        show_release(rec, page, zpath)

    # 8. Blackboard and reports ------------------------------------------------
    section(8, "Blackboard", "8. Blackboard (mock) and program coverage")
    rec.seg("cut")
    page.goto(f"{UI}/v/{cv_id}/blackboard")
    loc("text=Blackboard").first.wait_for(timeout=30000)
    rec.seg(label="Mock Blackboard: the real connection waits on IT")
    rec.nudge()
    rec.wait(700)
    conn = loc("button", has_text="Connect Blackboard")
    if conn.count():
        rec.click(conn.first, pause=1800)
    pick = loc("select").first
    if pick.count():
        rec.move_to(pick)
        rec.wait(1200)
    rec.seg("cut")
    page.goto(f"{UI}/reports")
    page.wait_for_load_state("networkidle")
    rec.seg()
    rec.nudge()
    rec.wait(1000)
    rec.scroll(350)
    rec.wait(2200)
    rec.seg("cut")


def nav_overview(rec: Rec, page):
    link = page.locator("nav a", has_text="Overview").first
    rec.click(link, pause=1200)
    page.locator("text=Things to check").first.wait_for(timeout=30000)


def set_count(rec: Rec, page, label: str, want: int):
    for _ in range(12):
        txt = page.locator("tr", has=page.locator(f"th:has-text('{label}')")).locator(".count").first.inner_text()
        n = int("".join(ch for ch in txt if ch.isdigit()) or 0)
        if n == want:
            return
        which = "One more" if n < want else "One fewer"
        rec.click(page.locator(f"button[aria-label='{which} {label}']"), pause=250)


def approve_all(rec: Rec, page, api: httpx.Client, form_id: int):
    bulk = page.locator("button", has_text="Approve all that passed the checks")
    if bulk.count():
        rec.click(bulk.first, pause=2200)
    for _ in range(6):
        left = page.locator(".qcard:not(.approved) button.primary:text-is('Approve'):not([disabled])")
        if not left.count():
            break
        rec.click(left.first, pause=1200)
    blocked = page.locator(".qcard:not(.approved)").count()
    if blocked:
        ISSUES.append(f"{blocked} question(s) could not be approved as written (a check failed)")


def pick_sub(subs: dict, item: dict | None, cond):
    if not item:
        return None
    for sid, s in subs.items():
        a = next((x for x in s["answers"] if x["item_id"] == item["item_id"]), None)
        if a and a["text"] and cond(a):
            return sid
    return None


def identical_twin(subs: dict, item: dict | None):
    if not item:
        return None
    seen = {}
    for sid, s in subs.items():
        a = next((x for x in s["answers"] if x["item_id"] == item["item_id"]), None)
        if a and a["text"]:
            if a["text"] in seen:
                return sid
            seen[a["text"]] = sid
    return None


def confirm_rest(api: httpx.Client, form_id: int, sec_id: int):
    for _ in range(2):  # overall feedback appears once every mark is confirmed
        grid = api.get(f"/api/grading/forms/{form_id}/sections/{sec_id}/grid").json()
        for row in grid["rows"]:
            sub = api.get(f"/api/grading/submissions/{row['submission_id']}").json()
            for a in sub["answers"]:
                s = a["score"]
                if s and s["confirmed"] is None:
                    pts = s["suggested"] if s["suggested"] is not None else 0
                    api.post(f"/api/grading/scores/{s['id']}/confirm", json={"points": pts})
            sub = api.get(f"/api/grading/submissions/{row['submission_id']}").json()
            for f in sub["feedback"]:
                if f["status"] == "suggested":
                    api.post(f"/api/grading/feedback/{f['id']}", json={"action": "approve"})


def show_release(rec: Rec, page, zpath: Path):
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        csv_name = next((n for n in names if n.lower().endswith(".csv") and "grade" in n.lower()),
                        next((n for n in names if n.lower().endswith(".csv")), None))
        pdf_name = next((n for n in names if n.lower().endswith(".pdf")), None)
        out = RUN / "downloads" / "release"
        z.extractall(out)
    panels = []
    if csv_name:
        panels.append((f"{csv_name} (for Blackboard's Grade Center)",
                       csv_table((out / csv_name).read_text(encoding="utf-8-sig"))))
    if pdf_name:
        img = pdf_pages_png(out / pdf_name, out / "fb")[0]
        panels.append((f"{pdf_name} (one student's feedback letter)", img_tag(img)))
    viewer = viewer_page(RUN / "downloads" / "release.html", f"Downloaded: {zpath.name}", panels)
    page.goto(viewer.resolve().as_uri())
    rec.nudge()
    rec.wait(3600)


# --------------------------------------------------------------------------- the edit
def closing_card() -> Path:
    lines = [
        ("Working now", 50, True),
        ("Read a syllabus, list what doesn't add up, fix it with a logged edit", 34, False),
        ("AI-written quizzes you check and approve · Word/PDF paper and a separate key", 34, False),
        ("Question bank by quiz · drafts from your own notes · marking with feedback", 34, False),
        ("", 6, False),
        ("Not working yet / waiting on approvals", 50, True),
        ("AURAK sign-in and a real Blackboard connection: waiting on IT (a mock is shown)", 34, False),
        ("Marking real student work: waiting on data-protection approval", 34, False),
        ("Accuracy check on hand-checked syllabi · faculty pilot · free AI tier for now", 34, False),
        ("Rough edges seen today: releasing marks needed a reload; the name filter hid ordinary words", 34, False),
        ("", 6, False),
        ("eduforge-aurak.netlify.app   ·   github.com/Nebiyu-6249/eduforge", 42, True),
    ]
    return card_image(RUN / "cards" / "close.png", lines, bg=CHARCOAL, gap=16)


def label_frame(src: str, label: str | None, cache: dict, outdir: Path) -> str:
    key = (src, label)
    if key in cache:
        return cache[key]
    im = Image.open(src).convert("RGB").resize((W, H), Image.LANCZOS)
    if label:
        d = ImageDraw.Draw(im)
        f = font(26, True)
        tw = d.textbbox((0, 0), label, font=f)[2]
        x0, y0 = W - tw - 56, H - 74
        d.rounded_rectangle((x0 - 18, y0 - 12, W - 38, y0 + 40), radius=10, fill=(26, 26, 26))
        d.text((x0, y0 - 2), label, font=f, fill=(255, 255, 255))
    p = outdir / f"o{len(cache):06d}.jpg"
    im.save(p, quality=92)
    cache[key] = str(p)
    return str(p)


def build(args):
    import imageio_ffmpeg

    data = json.loads((RUN / "edit.json").read_text(encoding="utf-8"))
    frames = sorted((t, p) for t, p in data["frames"])
    segs = [Seg(**{**s, "card": Path(s["card"]) if s["card"] else None}) for s in data["segs"]]
    close = closing_card()
    segs.append(Seg("card", 0, 0, card=close, dur=7.5, section="closing"))
    outdir = RUN / "edit"
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir()

    # timeline: [image, seconds, section, is_card] runs, sampled at 30 fps
    runs: list[list] = []
    cache: dict = {}
    times = [t for t, _ in frames]
    import bisect

    def state_at(t):
        i = bisect.bisect_right(times, t) - 1
        return frames[max(i, 0)][1] if frames else None

    for s in segs:
        if s.kind == "card":
            img = str(outdir / f"card_{len(runs)}.jpg")
            Image.open(s.card).convert("RGB").save(img, quality=95)
            runs.append([img, s.dur, s.section, True])
        elif s.kind != "cut" and s.end > s.start:
            n = int((s.end - s.start) / s.speed * FPS)
            for k in range(n):
                src = state_at(s.start + (k / FPS) * s.speed)
                if src is None:
                    continue
                img = label_frame(src, (f"({s.label})" if s.label == "sped up" else s.label), cache, outdir)
                if runs and runs[-1][0] == img and not runs[-1][3]:
                    runs[-1][1] += 1 / FPS
                else:
                    runs.append([img, 1 / FPS, s.section, False])
    # A screen that does not change at all is held for at most MAX_HOLD seconds (cards excepted):
    # a hard cut on a still picture, not a speed-up.
    for r in runs:
        if not r[3]:
            r[1] = min(r[1], MAX_HOLD)

    # One numbered file per output frame (hard links, so nothing is copied): exact 30 fps timing.
    seq = outdir / "seq"
    seq.mkdir()
    n = 0
    for r in runs:
        count = max(1, round(r[1] * FPS))
        r[1] = count / FPS
        for _ in range(count):
            dst = seq / f"{n:06d}.jpg"
            try:
                os.link(r[0], dst)
            except OSError:
                shutil.copyfile(r[0], dst)
            n += 1
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    OUT.parent.mkdir(exist_ok=True)
    subprocess.run([ff, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(seq / "%06d.jpg"),
                    "-vf", f"scale={W}:{H}:in_range=pc:out_range=tv,format=yuv420p", "-color_range", "tv",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-r", str(FPS), "-an",
                    "-movflags", "+faststart", str(OUT)], check=True)
    total = sum(r[1] for r in runs)
    by: dict[str, float] = {}
    for r in runs:
        by[r[2]] = by.get(r[2], 0) + r[1]
    acc = 0.0
    log(f"video: {OUT}  {total:.1f}s  {OUT.stat().st_size / 1e6:.1f} MB")
    for name, d in by.items():
        log(f"  {acc:6.1f}s  +{d:5.1f}s  {name}")
        acc += d
    # first frame and closing card for checking
    Image.open(runs[0][0]).save(DEMO / "first_frame.png")
    Image.open(close).save(DEMO / "closing_card.png")
    for i in data.get("issues") or []:
        log("issue while recording:", i)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true", help="only re-edit the last recording")
    ap.add_argument("--chrome", default=os.environ.get("DEMO_CHROME"), help="Chromium executable to use")
    args = ap.parse_args()
    if args.rebuild:
        build(args)
        return
    stack = Stack()
    stack.start()
    try:
        record(args)
    finally:
        stack.stop()
    build(args)


if __name__ == "__main__":
    main()
