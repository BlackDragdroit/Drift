# Drift

A self-hosted, single-user **study hub** for a degree at JKU Linz. Drift reads your courses,
timetable, exam dates, deadlines, grades and Moodle files from KUSSS and Moodle, registers you for
exams when you ask it to (or the minute registration opens), and plans your learning towards each
exam. You learn with [LearnHarness](https://github.com/amosblomqvist/learnharness), an AI tutor
that runs next to Drift and reads your course PDFs. On top of that come FSRS flashcards and a
practice mode. Drift runs as one Docker container with one data volume; LearnHarness is an
optional second one.

![Today](docs/screenshots/today.png)

**Today** answers "what now". *Learn next* shows one topic per subject, nearest exam first, picked from what your schedule says is due, then what is in progress, then what is unlocked, and starts a LearnHarness session for it. Below that: today's and tomorrow's lectures and exams, and a to-do list of open exam registrations and deadlines for the coming week.

## Highlights

| | |
|---|---|
| **Semester**: one card per course with its LVA numbers, ECTS, next date, exam status and learning progress, then every upcoming date from KUSSS and Moodle. Courses can be turned into subjects with one click. | ![Semester](docs/screenshots/semester.png) |
| **Exams and grades**: every exam date of your courses with its registration window, places and notes (e.g. which part exam a date is for). **Register…** checks KUSSS right before sending and reads the result back; a test run stops just before sending. **Register automatically** watches the window and submits the moment it opens, with a push notification about the result. Drift only ever registers for the exact date you chose and never signs you off. Grades show ECTS and a weighted average. | ![Exams and grades](docs/screenshots/exams.png) |
| **Calendar**: a month view of lectures, exams and deadlines, coloured by subject, filterable by subject, with the selected day's entries beside it. | ![Calendar](docs/screenshots/calendar.png) |
| **A page per subject**: *Overview* (the JKU courses behind it, their exam registrations and dates), *Learn* (plans, LearnHarness), *Material* (Moodle files of the courses, your PDFs) and *Practice* (exercises). | ![Subject](docs/screenshots/subject.png) |
| **LearnHarness**: plan a subject, or learn and practise a topic, in a LearnHarness session that Drift seeds with the exam date, your goal, the topic, your notes and the subject's PDFs (all by default; untick the ones it shouldn't use). Finished plan maps come back into Drift through the normal import preview. In the installed app, LearnHarness opens inside Drift's window. | ![Start a LearnHarness session](docs/screenshots/learnharness-start.png) |
| **Mind map of a plan**: chapters as containers, topics inside, prerequisite edges across them (green = satisfied, dashed = recommended). Unlocked topics are marked *Ready*; the side panel has description, objectives, prerequisites, exercises, flashcards, formulas, notes and the study timer. | ![Mind map](docs/screenshots/mind-map.png) |
| **Schedule**: the remaining topics spread over the days until the exam, prerequisites first, long topics split across days. It is recomputed whenever you open it and warns when the pace you need exceeds your daily capacity. Plans can be paused or marked finished so they leave Today. | ![Schedule](docs/screenshots/schedule.png) |
| **Flashcards (FSRS)**: cards from plans, your own, or generated from a topic and your notes. Each rating button shows the next interval. | ![Flashcards](docs/screenshots/flashcards.png) |

<p>
  <img src="docs/screenshots/today-phone.png" alt="Today on a phone" width="260" />
  &nbsp;
  <img src="docs/screenshots/calendar-phone.png" alt="Calendar on a phone" width="260" />
  &nbsp;
  <img src="docs/screenshots/outline-phone.png" alt="Plan outline on a phone" width="260" />
</p>

Works on the phone (bottom navigation, outline view of plans, bottom sheets) and installs as a
PWA with push notifications.

## Feature overview

- **JKU sync (read-only)**: every 6 hours, or *Sync now*, Drift logs in to KUSSS (headless browser
  for the login, plain HTTP after it) and reads courses, the timetable, exam dates and windows,
  registered exams and grades with ECTS. From Moodle it reads deadlines and file lists; PDFs are
  added to a subject on demand. Synced data never touches your progress, notes or attempts.
- **Material to go**: pick the PDFs you need (from Drift, or Moodle files not added yet) and save
  them to your device, one PDF or a ZIP.
- **Exam registration (the only write)**: confirm mode with a test run, or auto mode that polls
  shortly before the window opens and submits at opening, with bounded retries. Every attempt is
  logged with KUSSS's answer.
- **Subjects and courses**: create subjects from courses (one or all at once); a linked course sets
  the exam date on the subject's plans and brings its Moodle files.
- **Plans**: versioned JSON format ([spec](docs/plan-format.md), [example](docs/examples/signals-and-systems.json))
  with hierarchy *and* prerequisite graph, objectives, estimates, resources, embedded exercises and
  flashcards. Import JSON or a Markdown outline; re-import merges by id and keeps progress and notes;
  export with or without progress. Plans come from LearnHarness or from any LLM via the built-in
  generation prompt. Views: mind map (React Flow + ELK), outline, schedule, formula sheet.
- **Learning**: LearnHarness sessions per subject or topic, with the subject's PDFs; FSRS flashcards;
  practice mode for exercises (filters, exam mix, write your answer before the solution, attempt
  log) with weak spots and a retry list. Exercise sheets (PDF) can still be split into exercises
  by Claude.
- **Everyday**: study timer with a picture-in-picture pop-out, streak, full-text search over
  everything (LaTeX-aware), command palette (`Ctrl/Cmd+K`) and shortcuts (`?`).
- **Security and ops**: password login with TOTP second factor, university login encrypted at rest
  (separate key), LearnHarness reachable only through Drift's login, single Docker image, SQLite +
  uploads in `/data`, migrations on startup, scheduler with a run log, backup/restore ZIP,
  `/api/health`.

## Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2, SQLite (FTS5), Alembic, Pydantic v2, httpx, Playwright (JKU login), PyMuPDF, Anthropic SDK, py-fsrs, pywebpush
- **Frontend:** React 19, TypeScript, Vite, Tailwind v4, Radix, React Flow + ELK, KaTeX, TanStack Query, cmdk, Inter (self-hosted)
- **LearnHarness:** unmodified upstream release in its own container ([`deploy/learnharness/`](deploy/learnharness/)), Claude Code as its model provider
- **Deploy:** multi-stage `Dockerfile`, `docker-compose.yml`, Coolify guides

Docs: [architecture](docs/architecture.md) · [plan format](docs/plan-format.md) · [decisions](docs/decisions.md) · [study hub roadmap](docs/roadmap-study-hub.md) · [Coolify setup](docs/coolify-setup.md) · [LearnHarness setup](docs/learnharness-setup.md)

---

## Local development

Prerequisites: Python ≥ 3.11 with [`uv`](https://docs.astral.sh/uv/), Node ≥ 22.

```bash
cp .env.example .env            # set APP_PASSWORD, SECRET_KEY; COOKIE_SECURE=false for http
# backend
cd backend
uv sync                         # creates .venv with all deps
uv run playwright install --only-shell chromium   # only for the JKU connection
uv run uvicorn app.main:app --reload --port 8000
# frontend (second terminal)
cd frontend
npm install
npm run dev                     # http://localhost:5173, proxies /api to :8000
```

Log in with `APP_PASSWORD`. Import `docs/examples/signals-and-systems.json` to see a full plan.
Try the PDF review screen without an API key: `cd backend && uv run python scripts/seed_review_job.py`.

### Tests & checks

```bash
cd backend && uv run pytest            # 122 tests, incl. KUSSS/Moodle parsing and registration
                                       # against recorded pages (never a real JKU login)
cd backend && uv run ruff check .      # lint
cd frontend && npm run typecheck && npm test && npm run build
```

### Regenerating the typed API client

After changing API schemas:

```bash
cd backend && uv run python scripts/export_openapi.py && cd ../frontend && npm run gen:api
```

### Database migrations

Migrations run automatically on startup. To create one after changing models:

```bash
cd backend && uv run alembic revision --autogenerate -m "describe change"
```

---

## Configuration (environment variables)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `APP_PASSWORD` | yes | — | Login password |
| `SECRET_KEY` | yes | — | ≥ 16 chars, random |
| `CREDENTIALS_KEY` | for JKU | — | ≥ 32 chars, not the `SECRET_KEY`; encrypts the stored university login. Unset = JKU connection off |
| `PUBLIC_URL` | with LearnHarness | — | Drift's own address, e.g. `https://study.example.com` |
| `LEARNHARNESS_URL` | no | — | LearnHarness's public address; unset = LearnHarness buttons hidden |
| `LEARNHARNESS_API_URL` | no | `LEARNHARNESS_URL` | Another address for Drift's server calls to LearnHarness |
| `LEARNHARNESS_DOCS_DIR` | no | — | Where Drift's uploads are mounted in the LearnHarness container (e.g. `/drift-docs`); then sessions hand over PDFs by path, otherwise only their titles |
| `PUSH_CONTACT` | no | `mailto:drift@localhost` | Contact sent to push services |
| `ANTHROPIC_API_KEY` | for Claude features | — | PDF exercise extraction, flashcard / exercise generation |
| `ANTHROPIC_MODEL` | no | `claude-sonnet-5-5` | Model for those features |
| `DATA_DIR` | no | `/data` (Docker) / `./data` | SQLite DB + uploads; mount as a volume |
| `COOKIE_SECURE` | no | `true` | Set `false` only for plain-http local dev |
| `SESSION_TTL_DAYS` | no | `30` | Session lifetime (sliding) |
| `MAX_UPLOAD_MB` | no | `50` | PDF upload limit |
| `EXTRACT_CHUNK_PAGES` | no | `8` | Pages per Claude request when extracting exercises |
| `SCHEDULER_ENABLED` | no | `true` | Background tasks (sync, automatic registration, maintenance) |
| `LOG_LEVEL` | no | `info` | |

---

## Deploying on Coolify

A detailed guide is in [`docs/coolify-setup.md`](docs/coolify-setup.md). Short version:

1. **New Resource → Private Repository**, build pack **Dockerfile**, port `8000`, your `https://` domain.
2. **Environment variables**: `APP_PASSWORD`, `SECRET_KEY`, `CREDENTIALS_KEY`, `DATA_DIR=/data`, and optionally `ANTHROPIC_API_KEY`.
3. **Storages → Volume Mount → destination `/data`** (without it, a redeploy wipes your data).
4. Deploy. Migrations run on start; log in with `APP_PASSWORD`, then set up the second factor and
   the JKU connection under *Settings*. Enable *Auto Deploy* for push-to-deploy.

LearnHarness is a second Coolify app behind Drift's login (Traefik forward-auth), with Drift's
uploads folder mounted read-only: [`docs/learnharness-setup.md`](docs/learnharness-setup.md).

### Backup

Everything lives in the `/data` volume: `app.db` (SQLite) and `uploads/`. *Settings → Download
backup* gives you a consistent ZIP of both (stored university logins stay encrypted); *Restore*
re-imports it (the previous database is kept as `app.db.bak-…`). Copying the volume directory is a
valid backup too.

### Run with docker compose (local or on any VPS)

```bash
cp .env.example .env && $EDITOR .env
docker compose up -d --build
# http://localhost:8000
```

---

## Using it

1. **Connect JKU** under *Settings → Connections*; the first sync brings in courses, dates and grades.
2. On **Semester**, create subjects from your courses (*Create subjects for n courses*).
3. On a subject's **Learn** tab, *Plan with LearnHarness* (or paste an LLM's output into *Import
   plan* via the *Generation prompt*). Set the exam date if no course sets it.
4. Each day, **Today** shows what to learn next, today's and tomorrow's lectures, and what needs
   doing. *Learn with LearnHarness* opens a session for the topic; tick progress in the topic
   panel or the outline.
5. **Exams**: register for a date with *Register…*, or arm *Register automatically* before the
   window opens.
6. **Calendar** for the month at a glance; **Flashcards** reviews everything due (`Space` flips,
   `1–4` rates); **Practice** for exercises and weak spots.
7. Pause or finish plans from the plan menu so they leave Today.
8. **Search & shortcuts:** `Ctrl/Cmd+K` (or `/`) opens the command palette; `?` lists all shortcuts.
9. **Backup & restore, second factor, notifications, install as app:** *Settings*.

## Roadmap

The study-hub roadmap with status per phase is in [`docs/roadmap-study-hub.md`](docs/roadmap-study-hub.md).
Done: foundations (TOTP, encrypted credentials, scheduler, push), LearnHarness as a service, JKU
read sync, exam registration, the hub UI. Next: course registration once the next registration
period opens, and topic status and flashcards flowing back from LearnHarness.

## License

MIT — see [LICENSE](LICENSE).
