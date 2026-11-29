# Handover: finishing the demo video

Everything is built and proven except three scenes, which stopped because the
Gemini free tier ran out of requests for the day.

Read [`README.md`](README.md) in this folder first: it explains the pipeline.
This file is only what is left to do.

## Where it stopped

```
429 RESOURCE_EXHAUSTED
Quota exceeded for metric: generate_content_free_tier_requests,
limit: 500, model: gemini-3.5-flash-lite
Please retry in 14h33m
```

Scene 10 asks the real model to write five questions, on camera. That call
failed, so scenes 10, 11 and 12 (which need the quiz the model writes) were
never recorded. Nothing else was affected: reading a syllabus still works
without the model, so scenes 4 to 9 are recorded and built.

## What is done

| | |
|---|---|
| The whole pipeline | written, run end to end, and watched frame by frame |
| Scenes recorded | 4, 5, 6, 7, 8, 9, 13, 14, 15 |
| Scene clips built | 1, 2, 3, 4, 5, 6, 7, 8, 9, 13 (14, 15, 16, 17 may have finished after this was written; check `out/scenes/`) |
| Voice-over step | written and tested end to end with a synthetic voice, including a scene that had to be made longer |
| Proven once already | an earlier complete run produced a joined 6:33.8 video with all seventeen scenes, which was checked on contact sheets |

## What is left

1. **A working model key.** Put it in `demo/final/env.local` as `LLM_API_KEY`
   (and `LLM_PROVIDER` / `LLM_MODEL` if the provider changes). `serve.py`
   refuses to start with the fake model, on purpose.

2. **Record the three missing scenes**, then rebuild and join:

   ```bash
   # the backend must be running against the recording database
   cd backend && uv run python ../demo/final/serve.py     # terminal 1
   cd frontend && npm run dev                             # terminal 2

   # terminal 3
   uv run demo/final/record.py 10 11 12
   uv run demo/final/build.py
   ```

   `build.py` with no `--scenes` rebuilds every clip and joins them. If you
   want to save time, `--scenes 10 11 12` builds only those and still joins
   the whole thing.

3. **Check it**, as the brief asks:

   ```bash
   uv run demo/final/contact_sheet.py
   ```

   Then look at every sheet in `out/`: no subtitle over the app, no spinner
   left up, no error box, no blank page, every zoom on the right thing.

**Do not reset the database.** `demo/final/work/demo.db` is in exactly the
state scene 10 expects: CENG 411 uploaded and confirmed on camera, its three
lecture notes added, and no quiz yet. Resetting it means re-recording scenes 4
to 9 as well (which is fine, just slower: `uv run demo/final/prepare.py` then
`uv run demo/final/record.py`).

### If the database has been reset or looks wrong

```bash
rm -rf demo/final/work/demo.db demo/final/work/storage demo/final/work/shots
# restart serve.py, then:
uv run python demo/final/prepare.py
uv run demo/final/record.py          # all twelve recorded scenes
uv run demo/final/render_cards.py
uv run demo/final/build.py
```

## Things worth knowing before you touch it

* **Scenes 13, 14 and 15 are already recorded** and do not depend on the quiz,
  so they do not need re-recording after scene 12. Scene 15's metrics page will
  say "0 of 30 approved drafts" rather than "5 of 30"; the narration says "It
  says honestly when there is not enough data yet", which is true either way.
  Re-record scene 15 after 12 if you would rather it showed the five.

* **Lengths.** The scenes recorded so far come to about 6:40 before
  cross-fades, which joins to about 6:30. The brief's hard maximum is 6:40 for
  the finished video. Scene 8 is the one that runs long (about 44s against a
  32s target) because settling each finding re-runs the checks. If the total
  comes out over 6:40, the slack is in scene 8 and scene 11.

* **`wait_for_function` does not await a promise.** An `async () => ...`
  predicate is true the instant it is called. Scene 6 polls from Python for
  this reason (`wait_for` / `has_ceng411` in `record.py`). Do not replace it
  with an async predicate.

* **Confirming the syllabus asks through the browser's own confirm box.**
  `record.py` accepts dialogs; without that the click in scene 8 does nothing.

* **The manifest is written after every scene** (`work/shots/takes.json`), and
  recording a subset merges into it rather than replacing it. A run that stops
  half way keeps what it already has.

* **Zooms are drawn from full-resolution stills**, not from the screencast,
  which cannot give more than CSS pixels. See the README.

## The one thing to report back

The brief asks for a list of every change to the narration. There is one, and
it is only to the timings, not the words:

* Five scenes had more room than their words need, and the time was given back
  so the finished video fits the 6:40 maximum: scene 3 (14s to 13s), scene 5
  (12 to 11), scene 7 (26 to 23), scene 9 (16 to 13), scene 17 (16 to 14).
  Every scene still runs longer than its narration takes to read at 140 words
  a minute. **Not one word of the narration was changed.**

Everything the brief said to check against the app held: CENG 411's synthetic
syllabus really does say Midterm 25% in the weight table and 20% in the weekly
plan, really does list HW1 to HW4 in the plan with no homework row in the
weight table, and the quiz dialog really does offer HW1 as its first choice.
