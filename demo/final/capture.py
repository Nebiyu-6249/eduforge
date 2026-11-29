"""The machinery the recording uses: a visible cursor, a screencast, and marks.

Nothing here knows anything about EduForge. `record.py` holds the story; this
holds the camera.
"""

from __future__ import annotations

import base64
import json
import math
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
WORK = HERE / "work" / "shots"

# The browser is recorded at twice this size, then laid into the frame, so the
# small print in the application stays readable at 1080p.
VIEW_W, VIEW_H = 1600, 900
SCALE = 2

# A cursor that moves instantly reads as a machine. These are the paces of a
# hand and of ordinary typing.
MOVE_MS = 750
TYPE_CPS = 12.0


# --------------------------------------------------------------------------- #
# The cursor, drawn into the page so the screencast sees it
# --------------------------------------------------------------------------- #

CURSOR_JS = r"""
() => {
  if (window.__edufgCursor) return;
  const style = document.createElement("style");
  style.textContent = `
    #edufg-cursor {
      position: fixed; left: 0; top: 0; width: 26px; height: 26px;
      z-index: 2147483647; pointer-events: none;
      transform: translate(-2px, -2px);
      filter: drop-shadow(0 1px 2px rgba(16,24,40,.45));
    }
    .edufg-ripple {
      position: fixed; z-index: 2147483646; pointer-events: none;
      width: 14px; height: 14px; margin: -7px 0 0 -7px; border-radius: 50%;
      background: rgba(196,31,50,.35); border: 2px solid rgba(196,31,50,.85);
      animation: edufg-ripple 520ms cubic-bezier(.2,.7,.3,1) forwards;
    }
    @keyframes edufg-ripple {
      from { transform: scale(.4); opacity: 1; }
      to   { transform: scale(3.4); opacity: 0; }
    }`;
  document.documentElement.appendChild(style);

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.id = "edufg-cursor";
  svg.setAttribute("viewBox", "0 0 26 26");
  svg.innerHTML =
    '<path d="M3 2 L3 20.2 L7.8 15.8 L10.9 22.6 L14.3 21.1 L11.2 14.4 L17.7 13.9 Z"' +
    ' fill="#1a1a1a" stroke="#ffffff" stroke-width="1.6" stroke-linejoin="round"/>';
  document.documentElement.appendChild(svg);
  window.__edufgCursor = svg;

  window.__edufgMove = (x, y) => { svg.style.left = x + "px"; svg.style.top = y + "px"; };
  window.__edufgRipple = (x, y) => {
    const r = document.createElement("div");
    r.className = "edufg-ripple";
    r.style.left = x + "px";
    r.style.top = y + "px";
    document.documentElement.appendChild(r);
    setTimeout(() => r.remove(), 600);
  };
  window.__edufgMove(-100, -100);
}
"""


# --------------------------------------------------------------------------- #
# What a scene records besides pictures
# --------------------------------------------------------------------------- #

@dataclass
class Zoom:
    """Hold on one part of the screen. Boxes are in page CSS pixels.

    Every zoom is a hold on a picture that is not moving, so one screenshot at
    full device resolution is taken when it begins and the whole zoom is drawn
    from that. The screencast cannot give more than CSS pixels, and a zoom
    built from those would be soft exactly where the viewer is looking.
    """
    start: float
    end: float
    x: float
    y: float
    w: float
    h: float
    scale: float = 1.6
    still: str = ""


@dataclass
class Fast:
    """A stretch of waiting, to be shortened with a label saying so."""
    start: float
    end: float
    target: float


@dataclass
class SceneTake:
    number: int
    title: str
    # A scene recorded in two takes with a cut between them, as scene 8 is:
    # the findings are settled off camera, and the camera comes back for the
    # confirmation. Parts of one scene are joined without a cross-fade.
    part: int = 1
    frames: list[dict[str, Any]] = field(default_factory=list)   # {t, file}
    zooms: list[Zoom] = field(default_factory=list)
    fasts: list[Fast] = field(default_factory=list)
    duration: float = 0.0


class Camera:
    """Drives one page, records scenes, writes frames and a manifest."""

    def __init__(self, page, out: Path = WORK) -> None:
        self.page = page
        self.out = out
        self.cdp = page.context.new_cdp_session(page)
        self.takes: list[SceneTake] = []
        self._take: SceneTake | None = None
        self._dir: Path | None = None
        self._n = 0
        self._t0 = 0.0
        self._x, self._y = VIEW_W / 2, VIEW_H / 2
        self.cdp.on("Page.screencastFrame", self._frame)
        page.add_init_script(f"({CURSOR_JS})()")

    # ---- frames ----------------------------------------------------------
    def _frame(self, event: dict) -> None:
        try:
            self.cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
        except Exception:
            pass
        if self._take is None or self._dir is None:
            return
        # The clock is the wall clock, not the frame's own timestamp: the
        # screencast only sends a frame when something changes, so the last
        # frame of a scene that ends on a still picture would otherwise say the
        # scene ended when the picture stopped moving.
        at = self.t
        path = self._dir / f"{self._n:06d}.jpg"
        path.write_bytes(base64.b64decode(event["data"]))
        self._take.frames.append({"t": round(at, 4), "file": path.name})
        self._n += 1

    # ---- scenes ----------------------------------------------------------
    def start(self, number: int, title: str, part: int = 1) -> SceneTake:
        self._take = SceneTake(number=number, title=title, part=part)
        self._dir = self.out / f"scene{number:02d}{'abcd'[part - 1] if part > 1 else ''}"
        if self._dir.exists():
            shutil.rmtree(self._dir)
        self._dir.mkdir(parents=True)
        self._n = 0
        self._t0 = 0.0
        self.page.evaluate(CURSOR_JS)
        self.cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": 95,
            "maxWidth": VIEW_W * SCALE, "maxHeight": VIEW_H * SCALE, "everyNthFrame": 1,
        })
        self._wall = time.monotonic()
        print(f"  recording scene{number:02d}"
              f"{chr(96 + part) if part > 1 else ''} {title}", flush=True)
        return self._take

    def stop(self) -> SceneTake:
        assert self._take is not None
        self.page.wait_for_timeout(260)       # let the last paint land
        self.cdp.send("Page.stopScreencast")
        self.page.wait_for_timeout(120)
        take = self._take
        take.duration = round(self.t, 3)
        self.takes.append(take)
        print(f"    {len(take.frames)} frames, {take.duration:.1f}s", flush=True)
        self._take = None
        self._dir = None
        # Written after every scene, not only at the end: a run that stops on
        # scene ten must not throw away the nine before it.
        self.save()
        return take

    _wall: float = 0.0

    @property
    def t(self) -> float:
        """Seconds since this scene started, as the frames count them."""
        return time.monotonic() - self._wall if self._wall else 0.0

    # ---- marks -----------------------------------------------------------
    def zoom_on(self, selector_or_box, seconds: float, scale: float = 1.6,
                pad: float = 28.0, settle: float = 0.35) -> None:
        """Hold on an element for `seconds`, then carry on."""
        if isinstance(selector_or_box, str):
            box = self.page.locator(selector_or_box).first.bounding_box()
        else:
            box = selector_or_box
        if not box:
            print(f"    no box for {selector_or_box!r}; no zoom", flush=True)
            self.page.wait_for_timeout(int(seconds * 1000))
            return
        assert self._take is not None and self._dir is not None
        start = self.t
        still = self._dir / f"still{len(self._take.zooms):02d}.png"
        self.page.screenshot(path=str(still))
        self.page.wait_for_timeout(int((seconds + settle) * 1000))
        self._take.zooms.append(Zoom(
            start=round(start, 3), end=round(self.t, 3),
            x=max(box["x"] - pad, 0), y=max(box["y"] - pad, 0),
            w=box["width"] + pad * 2, h=box["height"] + pad * 2, scale=scale,
            still=still.name,
        ))

    def fast(self, target: float = 3.0):
        """`with cam.fast(3): ...` - the waiting inside is cut to 3 seconds."""
        camera = self

        class _Fast:
            def __enter__(self):
                self.start = camera.t
                return self

            def __exit__(self, *exc):
                assert camera._take is not None
                camera._take.fasts.append(Fast(start=round(self.start, 3),
                                               end=round(camera.t, 3), target=target))
                return False

        return _Fast()

    # ---- the hand --------------------------------------------------------
    def _ease(self, a: float) -> float:
        return a * a * (3 - 2 * a)

    def _ensure_cursor(self) -> None:
        """A navigation inside a scene throws the cursor away; draw it again."""
        if not self.page.evaluate("() => typeof window.__edufgMove === 'function'"):
            self.page.evaluate(CURSOR_JS)

    def move(self, x: float, y: float, ms: int = MOVE_MS) -> None:
        self._ensure_cursor()
        steps = max(int(ms / 16), 2)
        x0, y0 = self._x, self._y
        for i in range(1, steps + 1):
            k = self._ease(i / steps)
            cx, cy = x0 + (x - x0) * k, y0 + (y - y0) * k
            self.page.mouse.move(cx, cy)
            self.page.evaluate("([x, y]) => window.__edufgMove(x, y)", [cx, cy])
            self.page.wait_for_timeout(int(ms / steps))
        self._x, self._y = x, y

    def _centre(self, selector: str, nth: int = 0) -> tuple[float, float]:
        loc = self.page.locator(selector).nth(nth)
        loc.scroll_into_view_if_needed()
        self.page.wait_for_timeout(260)
        box = loc.bounding_box()
        if not box:
            raise RuntimeError(f"{selector} (nth {nth}) has no box on screen")
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def click(self, selector: str, nth: int = 0, ms: int = MOVE_MS, settle: int = 420) -> None:
        """Move the cursor there, ripple, and let the element itself be clicked.

        The cursor is what the viewer sees; the click goes through the locator,
        which waits for the element to be ready and hits it wherever it has got
        to. Clicking a remembered coordinate misses whenever the page moves
        while the cursor is travelling, and a missed click is a scene that
        shows nothing happening.
        """
        x, y = self._centre(selector, nth)
        self.move(x, y, ms)
        self._ensure_cursor()
        self.page.evaluate("([x, y]) => window.__edufgRipple(x, y)", [x, y])
        self.page.wait_for_timeout(110)
        self.page.locator(selector).nth(nth).click()
        self.page.wait_for_timeout(settle)

    def ripple(self, x: float, y: float) -> None:
        self._ensure_cursor()
        self.page.evaluate("([x, y]) => window.__edufgRipple(x, y)", [x, y])

    def hover(self, selector: str, nth: int = 0, hold: int = 700) -> None:
        x, y = self._centre(selector, nth)
        self.move(x, y)
        self.page.wait_for_timeout(hold)

    def type(self, text: str, cps: float = TYPE_CPS) -> None:
        self.page.keyboard.type(text, delay=1000.0 / cps)

    def pause(self, seconds: float) -> None:
        self.page.wait_for_timeout(int(seconds * 1000))

    def scroll(self, pixels: int, seconds: float = 2.0) -> None:
        """A slow, even scroll, the way a reader moves down a page."""
        steps = max(int(seconds * 30), 2)
        for i in range(steps):
            self.page.mouse.wheel(0, pixels / steps)
            self.page.wait_for_timeout(int(seconds * 1000 / steps))

    # ---- writing it down -------------------------------------------------
    def save(self) -> Path:
        """Write the manifest, keeping takes this run did not re-record.

        Recording one scene to try something again must not throw away what
        the other eleven know about themselves.
        """
        manifest = self.out / "takes.json"
        fresh = [
            {**asdict(t), "zooms": [asdict(z) for z in t.zooms],
             "fasts": [asdict(f) for f in t.fasts]}
            for t in self.takes
        ]
        kept: list[dict] = []
        if manifest.exists():
            done = {(t["number"], t.get("part", 1)) for t in fresh}
            try:
                old = json.loads(manifest.read_text(encoding="utf-8")).get("takes", [])
            except json.JSONDecodeError:
                old = []
            kept = [t for t in old if (t["number"], t.get("part", 1)) not in done]
        takes = sorted(kept + fresh, key=lambda t: (t["number"], t.get("part", 1)))
        manifest.write_text(json.dumps({
            "view": {"w": VIEW_W, "h": VIEW_H, "scale": SCALE}, "takes": takes,
        }, indent=1), encoding="utf-8")
        return manifest


def ease_pair(a: float) -> float:
    """Ease in and out, used by the builder for the zooms."""
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, a)))
