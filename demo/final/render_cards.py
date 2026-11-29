# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48"]
# ///
"""Render each designed card to a folder of PNG frames.

The animations are scrubbed rather than played: every frame sets the clock on
the page's own CSS animations and takes the picture. That makes the result the
same every time, which a recording of a playing animation is not.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
CARDS = HERE / "cards"
WORK = HERE / "work" / "cards"
FPS = 30
W, H = 1920, 1080

# Which card belongs to which scene. Kept in step with build.py, which uses
# the same list to tell a designed scene from a recorded one.
CARD_SCENES = {1: "title", 2: "problem", 3: "idea", 16: "results", 17: "close"}

SCRUB = """(ms) => {
  for (const a of document.getAnimations()) {
    a.pause();
    const total = (a.effect.getComputedTiming().delay || 0)
                + (a.effect.getComputedTiming().activeDuration || 0);
    a.currentTime = Math.min(ms, total);
  }
}"""


def render(name: str, seconds: float, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    frames = int(round(seconds * FPS))
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--force-color-profile=srgb", "--font-render-hinting=none"])
        page = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=1).new_page()
        page.goto((CARDS / f"{name}.html").as_uri(), wait_until="networkidle")
        page.wait_for_timeout(300)
        for i in range(frames):
            page.evaluate(SCRUB, i * 1000.0 / FPS)
            page.screenshot(path=str(out / f"{i:05d}.png"))
        b.close()
    return frames


if __name__ == "__main__":
    import json

    lengths = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    if not lengths:
        from script_source import load
        lengths = {str(s.number): s.target for s in load() if s.number in CARD_SCENES}
    if WORK.exists() and not lengths:
        shutil.rmtree(WORK)
    for number, name in CARD_SCENES.items():
        seconds = float(lengths[str(number)])
        n = render(name, seconds, WORK / f"scene{number:02d}")
        print(f"scene{number:02d} {name:<9} {seconds:5.1f}s  {n} frames", flush=True)
