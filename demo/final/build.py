# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=10", "pymupdf>=1.24"]
# ///
"""Turn the takes and the cards into the finished silent video.

    uv run demo/final/build.py
    uv run demo/final/build.py --scenes 7 8      # rebuild only those clips

What it does, per scene: lay every recorded frame into the window on the
background, shorten the stretches marked as waiting and label them, draw the
zooms from the sharp stills, hold the last frame until the scene is at least as
long as its narration needs, and burn the subtitles into the band at the
bottom. Then the scenes are joined with a short cross-fade.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import frame as F  # noqa: E402
from script_source import cues_for, load, srt, srt_time  # noqa: E402

WORK = HERE / "work"
SHOTS = WORK / "shots"
CARDS = WORK / "cards"
OUT = HERE / "out"
CLIPS = OUT / "scenes"

# The scenes that are designed cards rather than recordings of the app.
CARD_SCENES = {1: "title", 2: "problem", 3: "idea", 16: "results", 17: "close"}

FPS = 30
XFADE = 0.4
EASE_IN = 0.6          # seconds to ease a zoom in, and the same to ease out


def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    guess = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    for path in guess.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
        return str(path)
    raise SystemExit("ffmpeg is not on PATH. See demo/final/README.md.")


FFMPEG = ffmpeg()


# --------------------------------------------------------------------------- #
# Frames for one scene
# --------------------------------------------------------------------------- #

def ease(a: float) -> float:
    """Ease in and out, so a zoom never starts or stops abruptly."""
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, a)))


class Take:
    """One recorded take, able to say what the screen looked like at time t."""

    def __init__(self, data: dict, folder: Path) -> None:
        self.data = data
        self.folder = folder
        self.frames = data["frames"]
        self.duration = float(data["duration"])
        self.zooms = data.get("zooms", [])
        self.fasts = data.get("fasts", [])
        self._cache: tuple[str, Image.Image] | None = None

    # ---- the recorded clock, after the waiting is shortened ---------------
    def plan(self) -> tuple[float, list[tuple[float, float]]]:
        """Return the shortened length, and the (from, to) pieces that make it."""
        pieces: list[tuple[float, float]] = []
        at = 0.0
        out = 0.0
        for fast in sorted(self.fasts, key=lambda f: f["start"]):
            a, b, target = float(fast["start"]), float(fast["end"]), float(fast["target"])
            if a > at:
                pieces.append((at, a))
                out += a - at
            pieces.append((a, b))
            out += min(target, b - a)
            at = b
        if at < self.duration:
            pieces.append((at, self.duration))
            out += self.duration - at
        return out, pieces

    def source_time(self, t: float) -> tuple[float, bool]:
        """Where in the recording output-time `t` comes from, and whether sped up."""
        at_out = 0.0
        at_in = 0.0
        for fast in sorted(self.fasts, key=lambda f: f["start"]):
            a, b, target = float(fast["start"]), float(fast["end"]), float(fast["target"])
            if a > at_in:
                span = a - at_in
                if t < at_out + span:
                    return at_in + (t - at_out), False
                at_out += span
                at_in = a
            kept = min(target, b - a)
            if t < at_out + kept:
                k = (t - at_out) / kept if kept else 0.0
                return a + (b - a) * k, True
            at_out += kept
            at_in = b
        return at_in + (t - at_out), False

    # ---- pictures ---------------------------------------------------------
    def _open(self, name: str) -> Image.Image:
        if self._cache and self._cache[0] == name:
            return self._cache[1]
        image = Image.open(self.folder / name).convert("RGB")
        self._cache = (name, image)
        return image

    def shot_at(self, t: float) -> Image.Image:
        """The last frame captured at or before `t`; a still screen sends none."""
        chosen = self.frames[0]["file"]
        for f in self.frames:
            if f["t"] <= t:
                chosen = f["file"]
            else:
                break
        return self._open(chosen)

    def zoom_at(self, t: float) -> Image.Image | None:
        """If a zoom covers `t`, draw it from the sharp still taken for it."""
        for z in self.zooms:
            a, b = float(z["start"]), float(z["end"])
            if not (a <= t < b):
                continue
            still_name = z.get("still")
            if not still_name or not (self.folder / still_name).exists():
                return None
            still = Image.open(self.folder / still_name).convert("RGB")
            sx = still.width / F.APP_W                 # device pixels per CSS pixel

            span = b - a
            hold = max(span - EASE_IN * 2, 0.0)
            if t < a + EASE_IN:
                k = ease((t - a) / EASE_IN)
            elif t < a + EASE_IN + hold:
                k = 1.0
            else:
                k = ease(max(0.0, (b - t) / EASE_IN))
            if k <= 0.001:
                return None

            scale = 1.0 + (float(z["scale"]) - 1.0) * k
            view_w, view_h = F.APP_W / scale, F.APP_H / scale
            cx = float(z["x"]) + float(z["w"]) / 2
            cy = float(z["y"]) + float(z["h"]) / 2
            # Travel from the middle of the screen to the thing being looked at.
            cx = F.APP_W / 2 + (cx - F.APP_W / 2) * k
            cy = F.APP_H / 2 + (cy - F.APP_H / 2) * k
            left = min(max(cx - view_w / 2, 0.0), F.APP_W - view_w)
            top = min(max(cy - view_h / 2, 0.0), F.APP_H - view_h)
            box = (int(left * sx), int(top * sx), int((left + view_w) * sx), int((top + view_h) * sx))
            return still.crop(box).resize((F.APP_W, F.APP_H), Image.LANCZOS)
        return None

    def frame_at(self, t: float) -> tuple[Image.Image, bool]:
        src, fast = self.source_time(t)
        zoomed = self.zoom_at(src)
        return (zoomed if zoomed is not None else self.shot_at(src)), fast


# --------------------------------------------------------------------------- #
# The documents shown at the end of the download scene
# --------------------------------------------------------------------------- #

def document_pages() -> list[Image.Image]:
    """Page one of the question paper and of the answer key, laid on the background."""
    try:
        import fitz  # pymupdf
    except ImportError:
        return []
    out: list[Image.Image] = []
    for name in ("question_paper.pdf", "answer_key.pdf"):
        pdf = WORK / "downloads" / name
        if not pdf.exists():
            continue
        with fitz.open(pdf) as doc:
            if not doc.page_count:
                continue
            pix = doc[0].get_pixmap(dpi=190)
            page = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        height = F.BAND_TOP - 60
        width = int(page.width * height / page.height)
        page = page.resize((width, height), Image.LANCZOS)

        canvas = F.background().copy()
        shadow = Image.new("RGBA", (width + 60, height + 60), (0, 0, 0, 0))
        from PIL import ImageDraw, ImageFilter
        ImageDraw.Draw(shadow).rectangle([30, 36, 30 + width, 36 + height], fill=(16, 24, 40, 52))
        shadow = shadow.filter(ImageFilter.GaussianBlur(20))
        x = (F.CANVAS[0] - width) // 2
        y = 30
        canvas.paste(shadow.convert("RGB"), (x - 30, y - 30), shadow)
        canvas.paste(page, (x, y))
        out.append(canvas)
    return out


# --------------------------------------------------------------------------- #
# Building
# --------------------------------------------------------------------------- #

def encode(frames, path: Path, label: str) -> None:
    """Send finished frames straight into ffmpeg; nothing is written twice."""
    path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [FFMPEG, "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{F.CANVAS[0]}x{F.CANVAS[1]}",
         "-framerate", str(FPS), "-i", "-",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)],
        stdin=subprocess.PIPE)
    n = 0
    for image in frames:
        proc.stdin.write(image.tobytes())
        n += 1
        if n % 150 == 0:
            print(f"    {label}: {n} frames", end="\r", flush=True)
    proc.stdin.close()
    if proc.wait() != 0:
        raise SystemExit(f"ffmpeg failed on {path}")
    print(f"    {label}: {n} frames, {n / FPS:.1f}s        ", flush=True)


def card_frames(number: int, seconds: float):
    folder = CARDS / f"scene{number:02d}"
    files = sorted(folder.glob("*.png"))
    if not files:
        raise SystemExit(f"No card frames for scene {number}. Run render_cards.py.")
    total = int(round(seconds * FPS))
    for i in range(total):
        yield Image.open(files[min(i, len(files) - 1)]).convert("RGB")


def take_frames(takes: list[Take], seconds: float, extra: list[Image.Image] | None = None):
    """Frames for a recorded scene: its takes in order, then any stills, then a hold."""
    total = int(round(seconds * FPS))
    plans = [t.plan()[0] for t in takes]
    extra = extra or []
    extra_seconds = len(extra) * 2.0
    made = 0
    for take, length in zip(takes, plans):
        for i in range(int(round(length * FPS))):
            if made >= total:
                return
            image, fast = take.frame_at(i / FPS)
            canvas = F.compose(image)
            if fast:
                canvas = F.mark_sped_up(canvas)
            yield canvas
            made += 1
    for page in extra:
        for _ in range(int(round(2.0 * FPS))):
            if made >= total:
                return
            yield page.copy()
            made += 1
    # Hold the last picture until the narration has had its time.
    last = None
    while made < total:
        if last is None:
            if extra:
                last = extra[-1]
            else:
                take = takes[-1]
                last = F.compose(take.frame_at(plans[-1] - 1 / FPS)[0])
        yield last.copy()
        made += 1
    _ = extra_seconds


def with_subtitles(frames, cues, seconds: float):
    """Burn the cue that belongs to each moment."""
    for i, canvas in enumerate(frames):
        t = i / FPS
        lines: list[str] = []
        for cue in cues:
            if cue.start <= t < cue.end:
                lines = cue.lines
                break
        yield F.subtitle(canvas, lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", nargs="*", type=int, default=None)
    ap.add_argument("--no-join", action="store_true", help="build the clips but do not join them")
    ap.add_argument("--durations", type=Path, default=None,
                    help="JSON of scene number to seconds, to make a scene longer than its "
                         "narration needs. add_voiceover.py uses this when a reading runs long.")
    args = ap.parse_args()

    scenes = load()
    manifest = json.loads((SHOTS / "takes.json").read_text(encoding="utf-8"))
    by_scene: dict[int, list[Take]] = {}
    for data in manifest["takes"]:
        number = data["number"]
        part = data.get("part", 1)
        folder = SHOTS / f"scene{number:02d}{chr(96 + part) if part > 1 else ''}"
        by_scene.setdefault(number, []).append(Take(data, folder))
    for takes in by_scene.values():
        takes.sort(key=lambda t: t.data.get("part", 1))

    CLIPS.mkdir(parents=True, exist_ok=True)
    previous: dict[int, float] = {}
    older = OUT / "timeline.json"
    if older.exists():
        previous = {s["number"]: float(s["duration"])
                    for s in json.loads(older.read_text(encoding="utf-8"))["scenes"]}
    lengths: dict[int, float] = {}
    for scene in scenes:
        if scene.number in CARD_SCENES:
            lengths[scene.number] = scene.target
        else:
            takes = by_scene.get(scene.number)
            if not takes:
                # Not in the manifest: keep whatever length the last build gave
                # it, so rebuilding one clip does not move everything else.
                lengths[scene.number] = previous.get(scene.number, scene.target)
                continue
            recorded = sum(t.plan()[0] for t in takes)
            if scene.number == 12:
                recorded += 2.0 * len(document_pages())
            lengths[scene.number] = max(scene.target, recorded)

    if args.durations and args.durations.exists():
        override = json.loads(args.durations.read_text(encoding="utf-8"))
        for key, seconds in override.items():
            lengths[int(key)] = max(lengths[int(key)], float(seconds))

    wanted = args.scenes or [s.number for s in scenes]
    for scene in scenes:
        if scene.number not in wanted:
            continue
        seconds = lengths[scene.number]
        scene.duration = seconds
        scene.cues = cues_for(scene.narration, seconds)
        print(f"  scene{scene.number:02d} {scene.title} - {seconds:.1f}s", flush=True)
        if scene.number in CARD_SCENES:
            source = card_frames(scene.number, seconds)
        elif scene.number not in by_scene:
            raise SystemExit(f"Scene {scene.number} was never recorded.")
        else:
            extra = document_pages() if scene.number == 12 else []
            source = take_frames(by_scene[scene.number], seconds, extra)
        encode(with_subtitles(source, scene.cues, seconds),
               CLIPS / f"{scene.slug}.mp4", scene.slug)

    for scene in scenes:
        scene.duration = lengths[scene.number]
        if not scene.cues:
            scene.cues = cues_for(scene.narration, scene.duration)

    starts: dict[int, float] = {}
    at = 0.0
    for scene in scenes:
        starts[scene.number] = round(at, 3)
        at += scene.duration - XFADE
    total = at + XFADE

    (OUT / "eduforge-final-demo.srt").write_text(srt(scenes, starts), encoding="utf-8")
    write_cue_sheet(scenes, starts, total)
    (OUT / "timeline.json").write_text(json.dumps(
        {"fps": FPS, "xfade": XFADE, "total": round(total, 3),
         "scenes": [{"number": s.number, "title": s.title, "start": starts[s.number],
                     "duration": round(s.duration, 3), "words": s.narration} for s in scenes]},
        indent=1), encoding="utf-8")

    if not args.no_join:
        join([s for s in scenes], CLIPS, OUT / "eduforge-final-demo-silent.mp4")
    print(f"\n  total {int(total // 60)}:{total % 60:04.1f}", flush=True)
    return 0


def join(scenes, clips: Path, out: Path) -> None:
    """Cross-fade the clips together, in order."""
    files = [clips / f"{s.slug}.mp4" for s in scenes]
    missing = [f.name for f in files if not f.exists()]
    if missing:
        raise SystemExit(f"Missing clips: {', '.join(missing)}")

    inputs: list[str] = []
    for f in files:
        inputs += ["-i", str(f)]
    steps = []
    label = "0:v"
    offset = scenes[0].duration - XFADE
    for i in range(1, len(scenes)):
        nxt = f"x{i}"
        steps.append(f"[{label}][{i}:v]xfade=transition=fade:duration={XFADE}:offset={offset:.3f}[{nxt}]")
        label = nxt
        offset += scenes[i].duration - XFADE
    graph = ";".join(steps)
    cmd = [FFMPEG, "-y", "-loglevel", "error", *inputs,
           "-filter_complex", graph, "-map", f"[{label}]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart", str(out)]
    print("  joining the scenes", flush=True)
    subprocess.run(cmd, check=True)
    print(f"  {out}", flush=True)


def write_cue_sheet(scenes, starts: dict[int, float], total: float) -> None:
    lines = ["# EduForge demo: what to read, and when", "",
             "Record one file per scene into `demo/final/voice/` as `scene01.wav`,",
             "`scene02.wav` and so on. Leave half a second of silence at each end.",
             "A scene may run long: the video holds its last frame until you finish.", "",
             f"Total: {int(total // 60)} minutes {total % 60:04.1f} seconds.", "", "---", ""]
    for scene in scenes:
        a = starts[scene.number]
        b = a + scene.duration
        lines += [f"## Scene {scene.number}. {scene.title}", "",
                  f"**{srt_time(a)[:-4]} to {srt_time(b)[:-4]}**  "
                  f"({scene.duration:.0f} seconds; the words take about {scene.spoken_seconds:.0f})", "",
                  f"> {scene.narration}", ""]
    (OUT / "cue-sheet.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
