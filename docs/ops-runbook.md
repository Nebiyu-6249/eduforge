# EduForge: operations runbook

This is for the project team. There is no admin role in the tool (D2), so this file covers everything operational.

## Services

| Service | Command | Notes |
|---|---|---|
| API | `alembic upgrade head && uvicorn app.main:app` | Runs migrations on start (Dockerfile) |
| Worker | `python -m app.worker` | Runs extraction, generation and indexing jobs. Run several for throughput; on Postgres they never take the same job. On start, it re-queues jobs that a crashed worker left `running`. |
| DB | Postgres 16 + pgvector | `pgvector/pgvector:pg16` image |
| UI | Vite build served statically | `npm run build` → `frontend/dist` |

To run everything locally: `docker compose up --build`.

## Configuration

Set these as environment variables, or in `backend/.env`, which is git-ignored.

| Setting | Purpose |
|---|---|
| `DATABASE_URL` | Postgres URL (SQLite by default for development) |
| `STORAGE_DIR` | Uploaded files, plus cached page images under `pages/`. Back it up together with the DB. |
| `APP_ENV` | `development` or `production`. Only `development` allows the header sign-in, and only there may the demo run without an access code. |
| `AUTH_MODE` | `demo` (hosted prototype: a shared access code, then pick a role), `entra` (Microsoft Entra ID), or `dev` (the `X-Dev-User` header; refused unless `APP_ENV=development`) |
| `DEMO_ACCESS_CODE` | The shared code in front of the demo. **The server refuses to start in `demo` mode on a hosted instance without it.** Set it on the host, never in the repository. It is not authentication: it says nothing about who the visitor is and grants nothing, it only stops the link being walked into. |
| `DEMO_ACCESS_COOKIE_DAYS` | How long the code is remembered (default 7). |
| `ALLOW_IDENTITY_SWITCHING` | Whether a visitor may change role from the header without signing out. On for the demo: it is the only way to see the tool from more than one side. |
| `DEMO_AUTO_USER` | A role name to act as, skipping the picker. **Local use only**; the server refuses to start with it set on a hosted instance. |
| `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID` | From the app registration IT issues. **The server refuses to start in `entra` mode without both.** |
| `ENTRA_AUDIENCE` | The Application ID URI, only when it is not `api://<client-id>`. |
| `ENTRA_SCOPE` | The delegated scope, `access_as_user` by default. |
| `ENTRA_INSTANCE` | `https://login.microsoftonline.com` unless your tenant is somewhere else. |
| `NOTICE` | Banner text under the top bar, e.g. "Prototype: use made-up data only" |
| `STORAGE_BACKEND` | `fs` (files under `STORAGE_DIR`) or `db` (uploaded files in the database, for hosts that wipe their disk on restart, such as Render's free tier) |
| `SESSION_SECRET` | 32+ random bytes; signs the access cookie and the demo identity. Changing it asks everyone for the code again. |
| `COOKIE_SECURE=true`, `FRONTEND_URL`, `CORS_ORIGINS` | Production behind HTTPS. `FRONTEND_URL` is where the API sends a browser back after an external sign-in (university SSO, Blackboard OAuth), so it must be the address people actually use. `CORS_ORIGINS` lists every address allowed to call the API: while two front ends are served, both belong in it. |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` | Model gateway (D10). Providers: `ollama`, `gemini`, `groq`, `openrouter`, `openai_compat` |
| `LLM_EMBED_MODEL` | Embedding model; empty = built-in local embedder |
| `LLM_MAX_RPM` | Rate limit per model (free tiers ≈ 5–15) |
| `LLM_NO_RETENTION` | Set `true` **only** for a provider contracted not to retain or train on inputs. Until then, past exams and exam items never go to a hosted model (plan 14.10). |
| `WORKER_MODE` | `external` in production (separate worker), `inline` for a single dev machine |
| `SANDBOX_MODE` | `docker` in production (code exercises; student code in Phase 4); never `subprocess` there |
| `GATE2_MIN_APPROVED` | How many approved drafts gate 2 needs before a light-edit rate is believed (default 30). Below it the page says how many are still needed rather than showing a green gate. |
| `GRADING_ENABLED` | Phase 4 Grading Assist. Leave `false` until the university's data-protection approval (13.D). While off, every grading route answers 403 and V13 doesn't run. |
| `IDENTITY_KEY` | Required when grading is on. A Fernet key that encrypts student identities at rest. Generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. **Keep it separate from the DB backups.** Losing it makes stored identities unreadable; leaking it together with a backup exposes them. |
| `GRADING_LLM_APPROVED` | `true` only when the configured provider/hosting is the one named in the data-protection approval. When off, answer-key and code marking still run, but open answers get no suggestion. |
| `LMS_MODE` | `off` until IT registers the Blackboard REST application (13.C); `mock` runs against a built-in fake Blackboard (development and demos only); `blackboard` for real |
| `BLACKBOARD_URL`, `BLACKBOARD_APP_KEY`, `BLACKBOARD_APP_SECRET`, `BLACKBOARD_REDIRECT_URI` | From IT's Learn REST application registration. The redirect URI ends in `/api/lms/callback`. Faculty tokens are encrypted with `IDENTITY_KEY`. |
| `GRADING_SUGGEST_OFF` | Item types whose suggestions missed the calibration gate, e.g. `["case_study"]`. They stay manual. |

## Where the demo is hosted

| Part | Address | Deployed by |
|---|---|---|
| Frontend | https://eduforge-aurak.vercel.app | `cd frontend && npx vercel deploy --prod` |
| Frontend (old) | https://eduforge-aurak.netlify.app | Not deployed to any more; Netlify refuses new deploys on this account. Its config is kept, and the last build is still served |
| Backend | https://eduforge-api-muqc.onrender.com | Auto-deploys on every push to `main`; `render deploys create srv-dbnd4e3l550s73esohk0 --wait` forces one |

**Render's health check path must be `/api/health`.** It is the one route,
with the access-code endpoint, that answers before the code has been entered.
It was left pointing at `/api/auth/config` from the days of the SSO branch; the
first deploy of the sign-in work built and started correctly, failed its health
check for fifteen minutes against a route that no longer exists, and was rolled
back. The service runs fine and the deploy still never goes live.

The Vercel project is **not** connected to the GitHub repository, so a push
never deploys the frontend by itself. Connect it only if you want that; until
then the CLI is the only way the frontend changes.

`frontend/vercel.json` holds three things: the rewrite that sends `/api/...`
to Render, the single-page rewrite under it (so a deep link such as
`/v/2/quiz/6` opens on a refresh), and the cache headers, where built assets
carry a content hash so they are cached for a year while the page that names
them is never cached. The API rule has to stay above the catch-all, or every
API call is answered with the app's own HTML.

**`VITE_API_URL` must not be set on the Vercel project.** With it set the app
calls Render directly, the browser sees a second origin, and the access-code
cookie becomes third-party, which browsers do not send back: the site then sits
on the code screen for ever. Without it the app calls relative `/api` paths and
Vercel forwards them.

```
cd frontend
npx vercel env ls                     # should list no VITE_API_URL
```

`CORS_ORIGINS` no longer carries the hosted site, because the browser never
makes a cross-origin call to the API. It still matters for local development.
The old Netlify build does call across origins and will not get past the access
code; that site is finished, and `docs/phase-c-notes.md` says why.

## Looking after the public demo

The hosted prototype has no sign-in, so everything on it can be read and
downloaded by anyone with the link. Treat it as published.

```
cd backend
uv run python -m scripts.audit_demo_data          # what is on the live demo, and what looks real
uv run python -m scripts.rebuild_demo --dry-run   # what a rebuild would add
uv run python -m scripts.rebuild_demo             # invented courses, notes, a quiz and a sample class
```

`audit_demo_data` is read-only. It lists every course version with its
instructor, source file and materials, flags anything that is not clearly
invented (a university address, a real-looking name, a file not marked as a
sample), and says what would go with each course version if it were removed.
It exits non-zero when it finds something, so it can run in CI against the
demo.

`rebuild_demo` only adds. Removing is a person's decision, through the app's
own delete actions: a course from My courses, a quiz from Quizzes and exams, a
class from Marking. Deleting a course takes its stored file bytes with it
(`stored_blob`), which `tests/test_delete_course.py` checks.

While `AUTH_MODE=demo`, a syllabus that names an `aurak.ac.ae` address is held
back once at upload with a warning and an "Upload anyway" button. It is a
warning, not a block: somebody may have a reason, and a tool that only says no
gets worked around.

**Do not push while a rebuild is running.** Render auto-deploys on every push
to `main`, which restarts the service and stops whatever job is in flight.

Both scripts have to get past the access code now, so give them the code the
host is set to:

```
cd backend
EDUFORGE_ACCESS_CODE=... uv run python -m scripts.rebuild_demo
EDUFORGE_ACCESS_CODE=... uv run python -m scripts.audit_demo_data
```

They then act as the demo teacher, which is the account the demo belongs to.
Against a local instance in `AUTH_MODE=dev` the code is not needed and both
skip that step.

## Signing in

All of it is in `backend/app/auth/`, behind one interface, so nothing else
knows which mode is running. Three modes:

| Mode | Who it is for | How somebody is identified |
|---|---|---|
| `demo` | the hosted prototype | a shared access code, then a visitor picks one of three seeded roles |
| `entra` | production | Microsoft Entra ID: the browser signs in, the API validates the access token |
| `dev` | a developer's machine and the tests | the `X-Dev-User` header, plus `X-Dev-Roles` to try a role |

Roles are `Faculty`, `ProgramCoordinator` and `ProjectTeam`. In `entra` mode
they come from the token's `roles` claim and are never read from our database:
granting one is IT's act. Somebody signed in with no role sees one sentence
asking them to speak to IT. The two lists of addresses that used to decide
this, `TEAM_EMAILS` and `QA_VIEWER_EMAILS`, are gone.

To try a role locally:

```
curl -H "X-Dev-User: me@example.edu" -H "X-Dev-Roles: ProjectTeam" localhost:8000/api/me
```

**Turning Entra on** once IT has answered: set `AUTH_MODE=entra`,
`ENTRA_TENANT_ID` and `ENTRA_CLIENT_ID`, and clear `VITE_API_URL` on the
frontend so it calls the API through the same-origin proxy. Nothing else
changes; the rest of the application never knew which mode it was in.
`docs/entra-registration.md` is the request to IT, and
`docs/decisions-sign-in.md` says why the demo works the way it does.

## Routine tasks

- **Backups:** nightly `pg_dump` plus a copy of `STORAGE_DIR`. Test a restore every term.
- **Rotate the model API key:** change `LLM_API_KEY` and restart the API and workers. Every call is in `llm_call` (model, prompt version, tokens, latency, ok/error).
- **Rate limits:** a 429 shows on jobs as "rate-limited". The off-topic check (V11) falls back to a keyword check and says so. Lower `LLM_MAX_RPM` or change model.
- **Stuck jobs:** look at the `job` table (`status`, `error`). Restarting a worker re-queues `running` jobs.
- **Grading (Phase 4):** student identities are in `student_identity`, encrypted with `IDENTITY_KEY`. Every re-identification (roster view, release) is an `audit_event` with action `reidentify`. Releases are in `grade_release` (marks per pseudonym). Uploaded submission files are not kept: only anonymised answer text is stored. Each scoring run is a `grading_run` audit event saying which model received how many anonymised answers, and how many the identity guard blocked.
- **Audit:** `audit_event` holds sign-ins, uploads, locks, exports, downloads and material changes. Content edits are in `field_edit`; review decisions in `review_event` and `item_revision`.

## Evaluation (run each term)

```
cd backend
uv run python ../eval/extraction.py --synthetic   # parser regression check (CI runs this too)
uv run python ../eval/extraction.py               # real syllabi vs hand-checked gold in fixtures/gold
uv run python ../eval/generation.py SYLLABUS.pdf  # writes a review sheet for the team (plan 2.12)
uv run python ../eval/generation.py --synthetic STAT100 --min-pass 0.6   # what the nightly CI job runs (local Ollama model)
uv run python ../eval/generation.py --score generation_review.csv
uv run python ../eval/calibration.py              # Phase 4: suggested vs faculty marks; exit 1 if Gate 4 is missed
```

Repeat calibration every term on fresh anonymised samples (plan 14.9). Add any item type that drops below the gate to `GRADING_SUGGEST_OFF`.

Add new syllabi to `fixtures/` every term (plan 14.6). They hold faculty names, so keep them out of git.

## Incident checklist

1. **A wrong mark or item reached students?** Every export is recorded in `export` and `audit_event`, with who and which items.
2. **Suspected data leak to a model?** Check `llm_call` for the time window and provider. Exam material only goes out when `LLM_NO_RETENTION=true`. Student answers only go out when `GRADING_LLM_APPROVED=true`, after anonymisation, and a guard refuses any prompt that still holds a roster identity (the cell is then marked "Not sent to the model").
3. **A mark released by mistake?** Releases are in `grade_release` and `audit_event`. Correct it through an appeal (it keeps the history), then release again.
3. **Disable generation quickly:** set `LLM_PROVIDER=none` and restart. Uploads and review keep working.
