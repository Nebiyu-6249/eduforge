# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=10"]
# ///
"""Lay one frame every two seconds onto sheets, to watch the whole video at once.

    uv run demo/final/contact_sheet.py
    uv run demo/final/contact_sheet.py --every 1 --video out/scenes/scene11.mp4

Looking at every frame is the only way to catch a spinner that stayed up, a
subtitle over the app, or a zoom that landed on the wrong thing.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
WORK = HERE / "work" / "sheets"

COLS, ROWS = 6, 5
THUMB = (420, 236)
PAD = 14
LABEL = 22


def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    for path in base.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
        return str(path)
    raise SystemExit("ffmpeg is not on PATH.")


def font(size: int) -> ImageFont.ImageFont:
    for path in ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", type=Path, default=OUT / "eduforge-final-demo-silent.mp4")
    ap.add_argument("--every", type=float, default=2.0)
    args = ap.parse_args()
    if not args.video.exists():
        raise SystemExit(f"{args.video} is not there. Build it first.")

    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(args.video),
                    "-vf", f"fps=1/{args.every},scale={THUMB[0]}:{THUMB[1]}",
                    str(WORK / "%04d.png")], check=True)

    shots = sorted(WORK.glob("*.png"))
    per_sheet = COLS * ROWS
    f = font(17)
    made = []
    for sheet_no in range((len(shots) + per_sheet - 1) // per_sheet):
        batch = shots[sheet_no * per_sheet: (sheet_no + 1) * per_sheet]
        w = COLS * THUMB[0] + (COLS + 1) * PAD
        h = ROWS * (THUMB[1] + LABEL) + (ROWS + 1) * PAD
        sheet = Image.new("RGB", (w, h), (24, 26, 30))
        draw = ImageDraw.Draw(sheet)
        for i, shot in enumerate(batch):
            col, row = i % COLS, i // COLS
            x = PAD + col * (THUMB[0] + PAD)
            y = PAD + row * (THUMB[1] + LABEL + PAD)
            sheet.paste(Image.open(shot), (x, y))
            at = (sheet_no * per_sheet + i) * args.every
            draw.text((x + 2, y + THUMB[1] + 3),
                      f"{int(at // 60)}:{at % 60:04.1f}", font=f, fill=(190, 194, 200))
        path = OUT / f"contact-sheet-{sheet_no + 1:02d}.png"
        sheet.save(path)
        made.append(path)
        print(f"  {path}  ({len(batch)} frames)", flush=True)
    print(f"\n{len(shots)} frames, one every {args.every:g}s, on {len(made)} sheets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
