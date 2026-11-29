# EduForge — AI Teaching Resource & Assessment Support Tool

A faculty-only tool. Faculty upload a vetted AURAK syllabus. The tool extracts a structured course record and flags contradictions. Faculty settle them and lock a working version per course and term. Draft generation (Phase 2) builds on that locked version.

The spec and every decision behind it live in [HANDOFF.md](HANDOFF.md). Decisions D1–D13 are binding.

## Status

**Phase 1 (Course Registry) is built:**

| Part | Where |
|---|---|
| Extraction schema (fixed JSON) | `backend/app/extraction/schema.py` |
| DOCX reader (python-docx; merged cells deduplicated) | `backend/app/extraction/docx_reader.py` |
| PDF reader (pdfplumber; page-split tables stitched, soft wraps rejoined) | `backend/app/extraction/pdf_reader.py` |
| AURAK template mapper (headings, header fields, CLOs, weight table + CLO matrix, weekly plan, appendix programs) | `backend/app/extraction/mapper.py` |
| Normalisers (dates, terms, meeting days, CLO lists, assessment names) | `backend/app/extraction/normalize.py` |
| Validator V1–V13 plus EX (parser problems; V13 grading scale only with grading on) | `backend/app/validation/rules.py` |
| LLM gateway (one interface; `none`/`fake`/`ollama`/OpenAI-compatible; logs model + prompt version) | `backend/app/llm/` |
| Workflow: upload → edit (logged) → settle flags → lock → revise / roll over; coverage report | `backend/app/services/course_versions.py` |
| REST API | `backend/app/api/routes.py` |
| Review and lock UI | `frontend/` |

**The extraction fallback from HANDOFF §8.3 is built** (`backend/app/extraction/llm_fill.py`).

- **When it runs:** only if a core section (CLOs, weight table and matrix, weekly plan, appendix) is still empty after the parser, and a model is configured.
- **What the model gets:** that section's text and, for PDFs, images of its pages. The images handle tables without ruling lines, which the parser can't see.
- **What it must return:** the same fixed schema, put through the same normalisers.
- **Review:** each filled section raises an EX flag that faculty must settle before locking.
- **Failures:** if the model fails or is rate-limited, the section stays empty with a note saying so.

**Phase 2 core is built:** Draft Studio, Faculty Review, Quality Checks and export.

Exports are always **two files**: a student question paper (numbered questions, MCQ options as a lettered A./B./C./D. list, a name and ID line, no answers and no CLO/week/Bloom tags) and a faculty answer key (correct option, explanation, rationale per wrong option, tags). The export route takes `part: "paper" | "key"`; Assessment Builder form exports split the same way.

| Part | Where |
|---|---|
| Item schemas: MCQ, short answer, worked problem, practice set, lesson plan, case study, learning resource, rubric | `backend/app/drafts/schemas.py` |
| Versioned prompts, one per type, plus the judge and re-solve prompts | `backend/app/drafts/prompts.py` |
| Generation from the locked version only; regenerate-with-notes | `backend/app/drafts/service.py` |
| Quality checks (see below) | `backend/app/drafts/quality.py` |
| Review: suggested → under_review → approved / rejected | `backend/app/drafts/service.py` |
| Export of approved items only: a question paper and a separate answer key, DOCX or PDF | `backend/app/drafts/export.py` |
| Draft Studio UI | `frontend/src/pages/Drafts.tsx` |

The quality checks are:

- **Rule checks:** schema, the CLO exists, the week is valid, and per-type structure.
- **Skills fit:** questions aimed only at skills-type CLOs get a warning; those CLOs are better served by rubrics or activities.
- **Answer keys recomputed:**
  - numeric answers are recomputed in code with a safe evaluator;
  - MCQs are re-solved independently by the model, without seeing the key.
- **LLM judge:** scores CLO alignment and Bloom fit from 1 to 5.
- **Duplicates:** lexical similarity against the course's other drafts. Switch to embeddings once materials exist.

A failed *required* check blocks approval until the item is edited. A low judge score only warns.

**Since then, following IMPLEMENTATION_PLAN.md (full scope).** `PLAN_STATUS.md` tracks every plan task and each deliberate deviation.

| Phase | Built | Where |
|---|---|---|
| 2 extras | Materials library and grounding; metrics dashboard; LaTeX, diagrams, datasets and charts; code exercises with a sandbox | `app/materials/`, `app/metrics.py`, `app/drafts/rich.py`, `app/drafts/sandbox.py` |
| Hardening | OIDC SSO, audit log, upload guard, WCAG 2.1 AA audit, docs | `app/auth.py`, `app/audit.py`, `app/upload_guard.py`, `docs/` |
| 3 Assessment Builder | Blueprints, parallel forms, usage history, QTI, bank import, term diff, AI-solvability, shared banks, program coverage, QA viewer | `app/builder/`, `frontend/src/pages/Builder.tsx`, `Programs.tsx` |
| 4 Grading Assist | Ships **off** (`GRADING_ENABLED`) until data-protection approval (13.D). Covers: encrypted identities and pseudonyms; anonymisation and an outgoing-prompt guard; V13 and scale confirmation; key, code and rubric suggestions with verified evidence; confirmation grid; feedback approval; Grade Center CSV and PDF release; appeals; calibration harness (`eval/calibration.py`) | `app/grading/`, `frontend/src/pages/Grading.tsx` |
| 5 Blackboard | Ships **off** (`LMS_MODE`) until IT registers the REST application (13.C). Covers: `LmsAdapter` with a Blackboard Learn REST client (3-legged OAuth, refresh, retries, paging); course linking with code and term checks; push of approved forms; pull of submissions into Grading Assist; dry-run, then passback of confirmed grades only. `LMS_MODE=mock` runs it all against a fake Blackboard | `app/lms/`, `frontend/src/pages/Blackboard.tsx` |

## What a teacher sees

The people who use this are university teachers, many of them not technical,
opening the tool for the first time with no training. Every screen has to be
understandable at first sight, so the interface follows three rules:

1. **One main action per screen**, as the one filled crimson button. At most
   three actions on a card before the rest go behind "More".
2. **Plain words only on the surface.** One glossary runs through the UI, the
   exports, the edit log and the API's error messages: a CLO is a *learning
   outcome*, the CLO × assessment matrix is *the assessment table*, validator
   flags are *Things to check*, locking is *Confirm syllabus for this term*,
   and Draft Studio is the *Question bank*. Rule ids, model names, prompt
   versions and JSON pointers live inside a collapsed "Details for the team".
3. **One thing per step.** "Create a quiz or exam" is four steps — what you are
   making, what it should cover, how many of each type, write the questions —
   and the whole paper is written in one request.
4. **Work keeps going when you leave.** Writing a quiz, reading uploaded slides
   and working out marks run in the background; the quiz exists (and has its own
   page) from the moment you press Create, uploads show progress and time left,
   and a "Work in progress" panel by the bell takes you back when it is done.
   The quiz flow keeps its step in the address, so Back and refresh work.

The route a teacher takes: **Dashboard → Upload a syllabus → Things to check →
Confirm syllabus for this term → Create a quiz or exam → review and approve →
download the paper and the key → Marking.**

- [`docs/ux-check.md`](docs/ux-check.md) — the five-second check for every
  screen, and what had to change to pass it.
- [`docs/design-references.md`](docs/design-references.md) — which pattern came
  from Microsoft Forms, Canvas, GOV.UK, NN/g and Blackboard, and where it is
  used.
- [`docs/faculty-quickstart.md`](docs/faculty-quickstart.md) — the same route,
  written for the teacher rather than the team.

Accessibility is checked with axe-core (`wcag2a`, `wcag2aa`, `wcag21a`,
`wcag21aa`) on every route at 1440 px and 390 px, and the whole flow is usable
from the keyboard alone.

### Trying the marking without real students

`backend/scripts/seed_demo.py` seeds a STAT 100 syllabus, a ten-question paper
and a class of thirty invented students with their answers, idempotently,
against any database URL:

```bash
cd backend && uv run python -m scripts.seed_demo --database-url "$DATABASE_URL"
```

In open-access mode the Marking page also offers **Try it with a sample class
of 30 students**, which does the same thing from the browser. The students,
their ids and their answers are invented; `fixtures/demo/` holds the class list
and the answers as CSV.

## Hosted prototype

| Part | Where | Notes |
|---|---|---|
| Frontend | https://eduforge-aurak.vercel.app (Vercel) | `frontend/vercel.json` forwards `/api` to the backend, sends every other path to the app, and sets the cache headers. The browser sees one origin, so the sign-in cookies are first-party |
| Frontend (old) | https://eduforge-aurak.netlify.app (Netlify) | Finished. Netlify refuses new deploys on this account, and its build calls the API across origins, so the access-code cookie never comes back and the site sits on the code screen. Its config is kept but it is not the prototype |
| Backend | https://eduforge-api-muqc.onrender.com (Render, free web service, Frankfurt) | Built from `backend/Dockerfile` on every push to `main`. Sleeps after ~15 min idle; the first request then takes about a minute |
| Database | Render Postgres 16 `eduforge-db` (free) | **The free database expires on 7 Dec 2026.** Upgrade it in Render before then to keep the data |

Prototype settings on Render:
- `AUTH_MODE=demo`: a shared access code in front of the site, then a visitor picks one of three roles. No password, invented data, and every permission still enforced in the API. Switch to `entra` once IT issues the app registration ([`docs/entra-registration.md`](docs/entra-registration.md)).
- `STORAGE_BACKEND=db`: uploads live in Postgres, because the free disk is wiped on restart.
- Grading Assist is on, with rubric suggestions through Gemini, and the Blackboard connection runs in mock mode. A banner asks users for sample syllabi and made-up student data only.

**The access code is not a sign-in.** It says nothing about who the visitor
is and grants nothing; it only stops the link being walked into. Anyone given
the code can read and download every syllabus, slide and question on the site.
Keep it to invented courses, and check that it has stayed that way:

```bash
cd backend && EDUFORGE_ACCESS_CODE=... uv run python -m scripts.audit_demo_data
```

`scripts/rebuild_demo.py` puts the demo back from synthetic syllabuses. Both
are described in [`docs/ops-runbook.md`](docs/ops-runbook.md).

Redeploying:
- **Frontend:** `cd frontend && npx vercel deploy --prod`. Vercel builds the site itself with `npm run build`. **`VITE_API_URL` must stay unset on the project**: with it set the app calls the backend's own domain, the browser sees a second origin, and the access-code cookie is never sent back. If the folder is not linked yet: `npx vercel link --yes --project eduforge-aurak --scope nebiyu1`. The GitHub repository is deliberately **not** connected, so a push never deploys the frontend on its own.
- **Backend:** Render auto-deploys on every push to `main`. `render deploys create srv-dbnd4e3l550s73esohk0 --wait` forces one. A deploy restarts the service, which stops any job in flight, so do not push while a long run (writing a quiz, marking a class) is going on.
- **Health check:** Render's health check path must be `/api/health`. It is one of the two routes that answer before the access code; a deploy pointed anywhere else starts correctly and then times out against a route it cannot reach.

## Run it locally (no Docker needed)

```bash
# backend: SQLite by default
cd backend
printf "APP_ENV=development
AUTH_MODE=dev
" >> .env   # once; .env is git-ignored
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

# frontend
cd frontend
npm install
npm run dev          # http://localhost:5173
```

The dev server proxies `/api` to `http://127.0.0.1:8000`, so the browser sees one
origin and the app needs no `VITE_API_URL` (`VITE_DEV_API` points the proxy
somewhere else). Vercel does the same in production.

Sign in with any email: `AUTH_MODE=dev` trusts the `X-Dev-User` header, and `X-Dev-Roles` picks a
role to try (`Faculty`, `ProgramCoordinator`, `ProjectTeam`). It is refused unless
`APP_ENV=development`, so a hosted instance can never fall back to it.

**Docker:** `docker compose up --build` gives Postgres+pgvector, the API and the UI.

### LLM provider (D10)

The default is `LLM_PROVIDER=none`. V11 (off-topic text) then uses a keyword heuristic. To use a model:

| Provider | Env vars |
|---|---|
| Local Ollama | `LLM_PROVIDER=ollama LLM_MODEL=llama3.1:8b` |
| Groq free tier | `LLM_PROVIDER=groq LLM_MODEL=<model> LLM_API_KEY=...` |
| OpenRouter | `LLM_PROVIDER=openrouter LLM_MODEL=<model> LLM_API_KEY=...` |
| Gemini | `LLM_PROVIDER=gemini LLM_MODEL=<model> LLM_API_KEY=...` |
| Other OpenAI-compatible | `LLM_PROVIDER=openai_compat LLM_BASE_URL=... LLM_MODEL=...` |

Put these in `backend/.env`, which is git-ignored. The tests ignore it and never call a real model.

Verified on 2026-11-06 with `LLM_PROVIDER=gemini` and `LLM_MODEL=gemini-3.5-flash`. On the key used, `gemini-2.5-flash` returned errors. The gateway retries 429/5xx responses with backoff. If the judge still can't get through, the check is recorded as *skipped* and the draft is kept.

Free API tiers may train on what you send. Send them sample syllabi only, never real exam items, or use Ollama.

## Tests

```bash
cd backend
uv run pytest
```

**`test_acceptance_synthetic.py` is the acceptance seed from HANDOFF §9.** Five synthetic DOCX/PDF syllabi rebuild CSCI 372, CSAI 351, CENG 411, CENG 401 and STAT 100, each with its planted issues. The test checks three things:

- the validator raises every listed issue;
- it raises nothing else that would block locking;
- CSCI 372 comes out clean.

**`test_acceptance_real.py` runs on the real files in `fixtures/syllabi/`** (git-ignored, see the README there). For each file it checks three things:

- the core facts: term, CLO count, PLO count per program, weights summing to 100, and 16 weeks;
- every §9 issue, matched by message;
- that nothing else blocks locking.

As of 2026-11-06, CSCI 372, CSAI 351, CENG 411 and CENG 401 all pass. STAT 100 hasn't been supplied, so its tests skip.

The parser was tuned on these four. The real AURAK files differ from the handoff's description in several ways:

- **Header fields sit inside paragraphs**, e.g. "Course Title: … Course Code: …" on one line.
- **Weight-table cells hold both name and weight**, e.g. "Quizzes 15%".
- **Tables open with merged caption rows.**
- **"Addressed in course" tables don't always follow their own program.**
- **Some PDFs contain no space characters at all.**

## Settling assessment flags

Rules V2–V6 and V9 are all disagreements between the three places an assessment lives: the weight table,
the CLO × assessment matrix and the weekly schedule. The Assessments tab shows one reconciliation row per
assessment — `GET /api/course-versions/{id}/assessment-overview`, built on `app/validation/matching.py` —
with what each table says, the cells that disagree marked, and the open flags that touch that row.

**Edit** opens one dialog that edits all three places and saves them with a single `PATCH .../record`, so a
fix is one save and one coherent set of edit-log entries. The dialog carries one-click helpers (copy the
weight either way, copy the CLO list either way), warns inline when a due date is not a class meeting day
(V9), and **Add assessment** opens it empty so a new assessment arrives with real values in all three
tables — there are no placeholder stubs. Every flag whose evidence names an assessment also gets a **Fix**
button in the flags panel.

The edit log shows the same changes in words ("Week 12 · Quiz #1 · weight", "5% → 7%"), never JSON, and
folds the ops of one save into one row; the CSV export carries those readable columns alongside the raw
JSON Pointer and values for the audit.

## Workflow rules as implemented

- **Flags are never auto-fixed.**
  - When a faculty edit removes the cause, the flag becomes *cleared*.
  - Otherwise faculty *accept it as is*. Accepting an error needs a note.
  - Errors and warnings block locking; info flags don't.
- **Every edit is a JSON-Pointer op on the record, logged with old and new values (D5).** Edits are not routed for approval.
- **A locked version is read-only.**
  - Changing it creates a new version, with settled flags carried over.
  - Roll-over copies it to another term and clears the dates.
- **One locked working version per course and term.**
  - Re-locking your own course replaces your earlier version, which becomes *superseded*.
  - If a different faculty member already locked that course and term, locking is refused. HANDOFF §13.B is still open, so the tool doesn't silently replace someone else's version.
- **Faculty only see their own course versions.**
