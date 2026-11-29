# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=10", "pymupdf>=1.24"]
# ///
"""Put the recorded voice onto the video.

Record one file per scene into `demo/final/voice/`:

    scene01.wav  scene02.wav  ...  scene17.wav     (.m4a and .mp3 also work)

A scene with no file stays silent. Then:

    uv run demo/final/add_voiceover.py

Each recording is trimmed to half a second of silence at either end, cleaned up
a little, and brought to the same loudness. It starts half a second into its
scene. If a reading runs longer than its scene, that scene is made longer -
its last frame is held, and its subtitles are spread over the new length - and
everything after it moves along.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

OUT = HERE / "out"
CLIPS = OUT / "scenes"
VOICE = HERE / "voice"
TEMP = HERE / "work" / "voice"
USE = HERE / "work" / "with-voice"   # the clips the final join reads

LEAD_IN = 0.5          # the voice starts this far into its scene
TAIL = 0.5             # and the scene lasts at least this long after it ends
LUFS = -16.0
XFADE = 0.4

SUFFIXES = (".wav", ".m4a", ".mp3", ".flac", ".ogg")


def tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    for path in base.glob(f"Gyan.FFmpeg*/**/bin/{name}.exe"):
        return str(path)
    raise SystemExit(f"{name} is not on PATH. See demo/final/README.md.")


FFMPEG = tool("ffmpeg")
FFPROBE = tool("ffprobe")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def seconds_of(path: Path) -> float:
    out = run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)]).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def find_voice(number: int) -> Path | None:
    for suffix in SUFFIXES:
        path = VOICE / f"scene{number:02d}{suffix}"
        if path.exists():
            return path
    return None


# --------------------------------------------------------------------------- #
# One recording, cleaned up
# --------------------------------------------------------------------------- #

CLEAN = (
    # Silence at the ends is trimmed, then exactly 0.3 s is put back, so every
    # scene begins the same way however the room was when the reading started.
    "silenceremove=start_periods=1:start_duration=0.05:start_threshold=-50dB:"
    "detection=peak,areverse,"
    "silenceremove=start_periods=1:start_duration=0.05:start_threshold=-50dB:"
    "detection=peak,areverse,"
    "highpass=f=80,afftdn=nf=-25,"
    "adelay=300|300,apad=pad_dur=0.3"
)


def measure_loudness(path: Path) -> dict | None:
    """First pass of loudnorm, so the second can be exact rather than guessing."""
    result = run([FFMPEG, "-hide_banner", "-i", str(path), "-af",
                  f"{CLEAN},loudnorm=I={LUFS}:TP=-1.5:LRA=11:print_format=json",
                  "-f", "null", "-"])
    text = result.stderr
    start = text.rfind("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None


def clean_voice(path: Path, out: Path) -> float:
    out.parent.mkdir(parents=True, exist_ok=True)
    measured = measure_loudness(path)
    if measured:
        norm = (f"loudnorm=I={LUFS}:TP=-1.5:LRA=11:"
                f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
                f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
                f"offset={measured['target_offset']}:linear=true")
    else:
        norm = f"loudnorm=I={LUFS}:TP=-1.5:LRA=11"
    result = run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path),
                  "-af", f"{CLEAN},{norm}", "-ar", "48000", "-ac", "1", str(out)])
    if result.returncode != 0:
        raise SystemExit(f"Could not clean {path.name}:\n{result.stderr[-600:]}")
    return seconds_of(out)


# --------------------------------------------------------------------------- #
# Putting it together
# --------------------------------------------------------------------------- #

def main() -> int:
    timeline_path = OUT / "timeline.json"
    if not timeline_path.exists():
        raise SystemExit("Build the silent video first: uv run demo/final/build.py")
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    scenes = timeline["scenes"]

    VOICE.mkdir(exist_ok=True)
    for folder in (TEMP, USE):
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
    # The build's own clips are never written to, so this can be run again and
    # again without one held frame stacking on another.
    for clip in sorted(CLIPS.glob("scene*.mp4")):
        shutil.copy2(clip, USE / clip.name)

    print("Readings:")
    voices: dict[int, tuple[Path, float]] = {}
    for scene in scenes:
        source = find_voice(scene["number"])
        if source is None:
            print(f"  scene{scene['number']:02d}  (silent, no file)")
            continue
        cleaned = TEMP / f"scene{scene['number']:02d}.wav"
        length = clean_voice(source, cleaned)
        voices[scene["number"]] = (cleaned, length)
        room = scene["duration"] - LEAD_IN - TAIL
        flag = "" if length <= room else f"  needs {length - room:.1f}s more"
        print(f"  scene{scene['number']:02d}  {source.name:<14} {length:5.1f}s{flag}")

    # A scene that is too short for its reading is made longer.
    longer: dict[str, float] = {}
    for scene in scenes:
        if scene["number"] not in voices:
            continue
        needed = LEAD_IN + voices[scene["number"]][1] + TAIL
        if needed > scene["duration"] + 0.05:
            longer[str(scene["number"])] = round(needed, 3)

    if longer:
        print("\nMaking these scenes longer, holding the last frame:",
              ", ".join(f"scene{int(k):02d} to {v:.1f}s" for k, v in longer.items()))
        for key, wanted in longer.items():
            number = int(key)
            clip = CLIPS / f"scene{number:02d}.mp4"
            was = seconds_of(clip)
            held = TEMP / clip.name
            result = run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(clip),
                          "-vf", f"tpad=stop_mode=clone:stop_duration={max(wanted - was, 0):.3f}",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                          "-pix_fmt", "yuv420p", "-r", "30", str(held)])
            if result.returncode != 0:
                raise SystemExit(f"Could not lengthen {clip.name}:\n{result.stderr[-500:]}")
            shutil.copy2(held, USE / clip.name)
            for scene in scenes:
                if scene["number"] == number:
                    scene["duration"] = round(seconds_of(held), 3)

    # Where each scene now starts, with the cross-fades taken off.
    starts: dict[int, float] = {}
    at = 0.0
    for scene in scenes:
        starts[scene["number"]] = at
        at += scene["duration"] - XFADE
    total = at + XFADE

    print("\nJoining the scenes")
    import build  # noqa: PLC0415  - only needed once the clips are settled

    class _S:
        def __init__(self, scene):
            self.number = scene["number"]
            self.duration = scene["duration"]
            self.slug = f"scene{scene['number']:02d}"

    silent = OUT / "eduforge-final-demo-silent.mp4"
    build.join([_S(s) for s in scenes], USE, silent)

    # The voice track: every reading, at its own moment, over one long silence.
    # Input 0 is the video, input 1 the silence the readings sit on, and the
    # readings themselves follow.
    inputs: list[str] = ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=mono"]
    steps: list[str] = []
    for i, (number, (path, _length)) in enumerate(sorted(voices.items()), start=2):
        inputs += ["-i", str(path)]
        delay = int(round((starts[number] + LEAD_IN) * 1000))
        steps.append(f"[{i}:a]adelay={delay}|{delay}[v{i}]")
    graph = ";".join(steps)
    if steps:
        graph += ";"
    graph += "[1:a]" + "".join(f"[v{i}]" for i in range(2, len(voices) + 2))
    graph += f"amix=inputs={len(voices) + 1}:duration=first:normalize=0[a]"

    final = OUT / "eduforge-final-demo.mp4"
    print("Laying the voice onto the video")
    result = run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                  "-i", str(silent), *inputs,
                  "-filter_complex", graph, "-map", "0:v", "-map", "[a]",
                  "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                  "-movflags", "+faststart", "-shortest", str(final)])
    if result.returncode != 0:
        raise SystemExit(f"Could not add the voice:\n{result.stderr[-800:]}")

    # The subtitles, at their new times.
    from script_source import cues_for, load, srt
    script = load()
    for scene, data in zip(script, scenes):
        scene.duration = data["duration"]
        scene.cues = cues_for(scene.narration, scene.duration)
    (OUT / "eduforge-final-demo.srt").write_text(
        srt(script, {s.number: starts[s.number] for s in script}), encoding="utf-8")

    print(f"\n  {final}")
    print(f"  {OUT / 'eduforge-final-demo.srt'}")
    print(f"  total {int(total // 60)}:{total % 60:04.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
