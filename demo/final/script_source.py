"""Read `script.md` and turn it into scenes and subtitle cues.

The narration is the source of truth: everything downstream - the cue sheet,
the burned-in subtitles, the `.srt`, and how long each scene has to last - is
derived here, so changing a sentence changes the video.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "script.md"

# A voice at this pace is what the cue spacing assumes. The reader starts half
# a second into the scene, so the first cue is not on screen before the words.
WORDS_PER_MINUTE = 140.0
LEAD_IN = 0.5

# Two lines, about this wide. Wider than this and the eye has to travel; much
# narrower and a sentence shatters into fragments.
LINE_CHARS = 42
MAX_LINES = 2


@dataclass
class Cue:
    start: float      # seconds from the start of the scene
    end: float
    lines: list[str]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass
class Scene:
    number: int
    title: str
    target: float     # the least the scene may last, from script.md
    narration: str
    cues: list[Cue] = field(default_factory=list)
    duration: float = 0.0   # filled in once the video is known

    @property
    def slug(self) -> str:
        return f"scene{self.number:02d}"

    @property
    def words(self) -> int:
        return len(self.narration.split())

    @property
    def spoken_seconds(self) -> float:
        return self.words / WORDS_PER_MINUTE * 60.0


def _sentences(text: str) -> list[str]:
    """Split on sentence ends, keeping the punctuation with the sentence."""
    parts = re.split(r"(?<=[.!?:;])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _chunks(sentence: str) -> list[str]:
    """Break one sentence into pieces that fit two lines.

    Breaks at commas and conjunctions first, because that is where a reader
    pauses; only then on word count.
    """
    budget = LINE_CHARS * MAX_LINES
    if len(sentence) <= budget:
        return [sentence]

    # Prefer the natural pauses.
    pieces: list[str] = []
    current = ""
    for part in re.split(r"(?<=,)\s+|\s+(?=and |but |so |or |then )", sentence):
        candidate = f"{current} {part}".strip()
        if current and len(candidate) > budget:
            pieces.append(current)
            current = part.strip()
        else:
            current = candidate
    if current:
        pieces.append(current)

    # Anything still too long is cut on word count.
    out: list[str] = []
    for piece in pieces:
        while len(piece) > budget:
            cut = piece.rfind(" ", 0, budget)
            if cut <= 0:
                cut = budget
            out.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            out.append(piece)
    return out


def _wrap(text: str) -> list[str]:
    """Lay a cue out over at most two lines, kept near-equal in length."""
    words = text.split()
    if not words:
        return [""]
    if len(text) <= LINE_CHARS:
        return [text]
    # The break nearest the middle that keeps both lines inside the width.
    best: tuple[int, int] | None = None
    for i in range(1, len(words)):
        first, second = " ".join(words[:i]), " ".join(words[i:])
        if len(first) > LINE_CHARS or len(second) > LINE_CHARS:
            continue
        score = abs(len(first) - len(second))
        if best is None or score < best[0]:
            best = (score, i)
    if best is None:
        half = len(words) // 2 or 1
        return [" ".join(words[:half]), " ".join(words[half:])]
    return [" ".join(words[: best[1]]), " ".join(words[best[1]:])]


def cues_for(narration: str, duration: float) -> list[Cue]:
    """Space the cues across the scene in proportion to how long each takes to say."""
    pieces: list[str] = []
    for sentence in _sentences(narration):
        pieces.extend(_chunks(sentence))
    if not pieces:
        return []

    weights = [max(len(p.split()), 1) for p in pieces]
    total = sum(weights)
    # The words occupy from LEAD_IN to the end of the scene, less a short tail
    # so the last cue does not vanish on the cut.
    tail = min(0.35, duration * 0.05)
    span = max(duration - LEAD_IN - tail, 0.5)

    cues: list[Cue] = []
    at = LEAD_IN
    for piece, weight in zip(pieces, weights):
        length = span * weight / total
        cues.append(Cue(start=round(at, 3), end=round(at + length, 3), lines=_wrap(piece)))
        at += length
    return cues


def load(script: Path = SCRIPT) -> list[Scene]:
    text = script.read_text(encoding="utf-8")
    scenes: list[Scene] = []
    pattern = re.compile(r"^## Scene (\d+)\.\s*(.+?)\s*$", re.M)
    marks = list(pattern.finditer(text))
    for i, m in enumerate(marks):
        body = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        target_line = re.search(r"^target:\s*([0-9.]+)\s*$", body, re.M)
        if not target_line:
            raise SystemExit(f"Scene {m.group(1)} has no `target:` line.")
        narration = body[target_line.end():].strip()
        narration = " ".join(line.strip() for line in narration.splitlines() if line.strip())
        scenes.append(Scene(number=int(m.group(1)), title=m.group(2),
                            target=float(target_line.group(1)), narration=narration))
    if [s.number for s in scenes] != list(range(1, len(scenes) + 1)):
        raise SystemExit("The scenes in script.md are not numbered 1..N in order.")
    return scenes


def srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt(scenes: list[Scene], starts: dict[int, float]) -> str:
    out: list[str] = []
    n = 0
    for scene in scenes:
        for cue in scene.cues:
            n += 1
            a, b = starts[scene.number] + cue.start, starts[scene.number] + cue.end
            out.append(f"{n}\n{srt_time(a)} --> {srt_time(b)}\n{cue.text}\n")
    return "\n".join(out)


if __name__ == "__main__":
    total_target = 0.0
    for scene in load():
        scene.cues = cues_for(scene.narration, scene.target)
        total_target += scene.target
        print(f"{scene.slug}  target {scene.target:5.1f}s  spoken {scene.spoken_seconds:5.1f}s  "
              f"{scene.words:3d} words  {len(scene.cues)} cues  {scene.title}")
        if scene.spoken_seconds > scene.target:
            print(f"        TOO LONG: the words need {scene.spoken_seconds - scene.target:.1f}s more")
    print(f"\ntotal target {total_target:.0f}s = {int(total_target // 60)}:{int(total_target % 60):02d}")
