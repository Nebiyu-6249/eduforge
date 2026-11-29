# The final demo video

A six-minute video of EduForge: five designed cards and twelve recordings of
the real application, with the narration burned in as subtitles and a silent
audio track waiting for a voice.

The narration in [`script.md`](script.md) is the source of truth. The subtitle
cues, the cue sheet and the length of every scene are worked out from it, so
changing a sentence there changes the video.

## The three commands

```bash
uv run demo/final/record.py          # drive the app and capture the scenes
uv run demo/final/build.py           # lay them into the frame and make the video
uv run demo/final/add_voiceover.py   # put your recorded voice on it
```

Each one can be narrowed while you are working on a single scene:

```bash
uv run demo/final/record.py 10 11            # re-record two scenes
uv run demo/final/build.py --scenes 10 11    # rebuild their clips only
```

## What comes out

Everything lands in `out/`, which is git-ignored:

| File | What it is |
|---|---|
| `eduforge-final-demo-silent.mp4` | the whole video, subtitles burned in, no sound |
| `eduforge-final-demo.mp4` | the same with your voice on it, after the third command |
| `eduforge-final-demo.srt` | the same words as a subtitle file |
| `cue-sheet.md` | every scene, when it starts, and exactly what to read |
| `scenes/sceneNN.mp4` | one clip per scene, to play while you record over it |
| `timeline.json` | where each scene starts and how long it is |

## Recording the voice

1. Open `out/cue-sheet.md`, or play `out/scenes/sceneNN.mp4` for the scene.
2. Record one file per scene into `voice/`: `scene01.wav` ... `scene17.wav`.
   `.m4a` and `.mp3` work too. A scene with no file stays silent.
3. Leave about half a second of silence at each end; it is trimmed to an even
   0.3 seconds. A quiet room and a headset microphone are enough: the loudness
   is levelled for you, at -16 LUFS, with a high-pass and a light denoise.
4. Read slightly ahead of the subtitle, never behind it.
5. If a scene runs long, say so with your voice and carry on. The scene is made
   longer for you: its last frame is held, its subtitles are spread over the
   new length, and everything after it moves along.
6. Run `uv run demo/final/add_voiceover.py`.

## Changing a sentence

Edit `script.md`, then `uv run demo/final/build.py`. The cues, the `.srt` and
the cue sheet all follow. If the new sentence needs more time than the scene
has, the scene grows to fit it; `python demo/final/script_source.py` prints
what every scene needs before you build.

## Before you can record

The recording runs against a local copy with invented data in it, never the
live site: the hosted backend sleeps, its access code must not appear in a
video, and a fresh database makes the recording repeatable.

1. **`env.local`** in this folder, git-ignored, holding at least:

   ```
   APP_ENV=development
   AUTH_MODE=demo
   DEMO_ACCESS_CODE=demo-video
   SESSION_SECRET=<32 random bytes>
   DATABASE_URL=sqlite:///<absolute path>/demo/final/work/demo.db
   STORAGE_BACKEND=fs
   STORAGE_DIR=<absolute path>/demo/final/work/storage
   WORKER_MODE=inline
   GRADING_ENABLED=true
   GRADING_LLM_APPROVED=true
   IDENTITY_KEY=<a Fernet key>
   LMS_MODE=mock
   NOTICE=Prototype for testing: pick a role to look around. Use sample syllabi and made-up student data only.
   LLM_PROVIDER=... LLM_MODEL=... LLM_API_KEY=...
   ```

   The model settings are the real ones from `backend/.env`. The questions in
   the video are written by that model while the camera is running; `serve.py`
   refuses to start with the fake one.

2. **A fresh database and the data that exists before the camera rolls:**

   ```bash
   rm -rf demo/final/work/demo.db demo/final/work/storage
   cd backend && uv run python ../demo/final/serve.py       # in one terminal
   cd frontend && npm run dev                               # in another
   uv run python demo/final/prepare.py                      # in a third
   ```

   `prepare.py` uploads and confirms CENG 401 and CSAI 351, seeds the STAT 100
   sample class for the look at marking, and writes `CENG411_sample.docx` and
   the three lecture notes under `work/`. CENG 411 is the one uploaded on
   camera, so it is deliberately not in the database.

3. **Tools:** Node, `uv`, Playwright with Chromium, and a full `ffmpeg` (the
   one Playwright bundles has neither `libx264` nor the filters this needs).
   On Windows: `winget install Gyan.FFmpeg`.

## How it is put together

* `script_source.py` reads `script.md` into scenes and cues. Cues are at most
  two lines of about 42 characters, broken where a reader pauses, and spaced
  across the scene in proportion to how long each takes to say at 140 words a
  minute, starting half a second in.
* `capture.py` is the camera: a cursor drawn into the page so the recording
  sees it, eased mouse moves, typing at about twelve characters a second, a
  ripple on each click, and the Chrome DevTools screencast.
* `record.py` is the story: what happens on screen in each of the twelve
  recorded scenes.
* `cards/` holds the five designed scenes as small HTML pages using the
  application's own tokens. `render_cards.py` scrubs their animations frame by
  frame, so they come out the same every time.
* `frame.py` draws the 1920x1080 frame: the background, the window, the
  "Sped up" label, and the subtitle band.
* `build.py` puts it together, shortens the stretches marked as waiting,
  draws the zooms, and joins the scenes with a short cross-fade.
* `contact_sheet.py` lays one frame every two seconds onto sheets, for
  watching the whole thing at a glance before handing it over.

### Two details worth knowing

**Zooms are drawn from stills, not from the recording.** The screencast cannot
give more than CSS pixels however the browser is configured, and a zoom built
from those is soft exactly where the viewer is looking. Every zoom is a hold on
a picture that is not moving, so the camera takes one screenshot at full device
resolution when the zoom begins and the whole move is drawn from that.

**Waiting is shortened, never faked.** A stretch marked with `cam.fast(...)` is
resampled down to the given number of seconds, and a small "Sped up" label sits
in the corner of the frame for exactly as long as it is shortened. Nothing else
about the timing is touched.
