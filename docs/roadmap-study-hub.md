# Roadmap: Drift as a study hub

Status: draft, agreed direction 2026-12-12. Nothing here is built yet.

Goal: Drift becomes the one place for the whole degree. LearnHarness does plan creation and
teaching; Moodle and KUSSS (JKU) feed courses, materials, deadlines, exams and grades in; exam and
course registrations can be done from Drift, including fully automatic registration for
limited-place slots.

## Decisions taken

| Question | Decision |
|---|---|
| Where LearnHarness runs | As a second service on the Coolify server, next to Drift, reachable only through Drift's login. Claude Code CLI inside the container, authenticated with a subscription token. |
| How Drift reaches KUSSS/Moodle | Drift stores the JKU login encrypted and signs in itself (JKU SSO, Shibboleth). Syncs run on the server. |
| Registrations | Both: prepared + one-click confirm by default, plus an opt-in fully automatic mode that registers the moment registration opens. |
| Data to import | Moodle materials, Moodle assignments/deadlines/events, KUSSS courses (LVAs) + exam dates, grades + ECTS. |

## What we know already

- **LearnHarness** (v0.8.0, AGPL-3.0) is a Next.js server with an Electron shell. `npm run build && npm start`
  runs it headless. It has **no login**: anyone who reaches the port can use it, so it must sit
  behind an access gate. `LH_ALLOWED_HOSTS` must list the public host name. Data lives in plain
  files under `LH_DATA_DIR` (chats, jobs, knowledge graph). Claude Code is a supported provider
  (CLI ≥ 2.1.259 on the server, run without tools, LH exposes its own tools over a loopback MCP
  bridge). Its *plan* is a per-lesson Mermaid DAG created by `plan_init` after a probing phase;
  Drift's plan is a whole-course topic DAG with an exam date. Same shape, different scope.
  It has a plugin system with backends, which is the intended extension point.
- **License:** run LearnHarness unmodified as its own service and talk to it over HTTP/plugin.
  Do not copy LearnHarness code into Drift; Drift stays MIT. A LearnHarness plugin we write is
  part of LearnHarness and is AGPL.
- **JKU Moodle** (`moodle.jku.at`): login only via JKU SSO (Shibboleth). Web services are on but
  the **mobile web service is disabled** (`enablemobilewebservice: 0`), so no app tokens. Access
  has to go through an SSO session cookie plus the AJAX endpoints the web UI itself uses, with
  HTML parsing where those are not enough.
- **KUSSS** (`www.kusss.jku.at`): same JKU SSO, no public API. Scraping a logged-in session.
  KUSSS also offers a personal iCal export for appointments.
- **Second factor:** none asked for Moodle/KUSSS, even from a fresh headless browser (spike 2b).

## Phase 0: spikes (decide feasibility before building)

1. **LearnHarness headless.** Docker image from a pinned LearnHarness release tag, Claude Code CLI
   installed, `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`. Prove: a session can be started
   and the plan read **programmatically** (HTTP API `api/chats`, `api/chat`, stream), or via a
   plugin backend. Output: a Mermaid plan from a test goal, converted to Drift's plan format.
2. **JKU SSO.** Script that signs in with username/password through the Shibboleth form, then
   reads one Moodle page (course list) and one KUSSS page (my courses). Answers the MFA question
   and how long a session lives.

If spike 1 shows no usable programmatic entry point, fall back to: Drift calls the Claude CLI
itself with LearnHarness's probe-then-plan approach for plan creation, and links out to
LearnHarness only for teaching.

### Spike results (2026-12-12)

**Spike 1, LearnHarness headless: works.** Files in `spikes/learnharness/`.

- Image: unmodified LearnHarness v0.8.0 on `node:26-bookworm-slim` + `@anthropic-ai/claude-code`
  (2.1.341), 1.6 GB, runs as non-root. Settings seeded with the Claude Code opt-in and
  `claude-code` model slots. `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`, one line,
  108 chars) authenticates the CLI; LearnHarness passes it through.
- API driven from outside: `POST /api/chats {title}` → id; `POST /api/chat {chatId, input:{type:"text"}}`;
  `GET /api/chats` (busy flag), `GET /api/chats/:id` (full record). Writes need an `Origin` header
  equal to the LearnHarness origin. A real probe turn ran on the subscription: the prober read the
  (empty) graph and asked its first `ask_user_question`.
- The plan is `tree: {nodes:[{id,title}], edges:[{from,to}]}` on the chat record (`from` is the
  prerequisite), checked on a real 13-node session. Mapping to Drift's plan format is direct.
- Consequence for the design: planning is **interactive** (the probe asks questions before
  `plan_init`). Drift starts the session and seeds it, the learner answers in the LearnHarness UI,
  Drift reads `tree` when it appears and offers it in the import preview.
- To fix for production: start with `node .next/standalone/server.js` (Next warns that
  `next start` does not fit `output: standalone`; check LearnHarness's `build-server.mjs`).

**Spike 2, JKU SSO: password login is not a plain form post.** Script in `spikes/jku/`.

- Chain: service → Shibboleth (`shibboleth.im.jku.at`, local-storage step) → **NetIQ Access
  Manager** (`access.jku.at/nidp`) → device-fingerprint page (JavaScript computes device
  attributes) → login form `Ecom_User_ID` / `Ecom_Password` → SAML back.
- Without the fingerprint the server answers with an empty page. The fingerprint is a security
  control (risk-based login); Drift must not fake it. Plain HTTP (httpx) login is therefore out.
- Moodle's guest pages carry a `sesskey` too, so "has sesskey" is not a login check; use the
  course list.

**Spike 2b, JKU SSO with a real headless browser: works, no second factor.**
`spikes/jku/browser_probe.py` (Playwright, headless Chromium) runs the genuine login page incl.
the device check, fills `Ecom_User_ID` / `Ecom_Password`, and lands in Moodle; the same SSO session
then opens KUSSS without a second login.

- **Moodle:** the web UI's AJAX endpoint works with the session's `M.cfg.sesskey`:
  `core_course_get_enrolled_courses_by_timeline_classification` (10 courses in progress) and
  `core_calendar_get_action_events_by_timesort` (35 upcoming events: `assign`, `quiz`, `zoom`,
  each with `timesort`, `url`, `course`, `overdue`). Course shortnames carry semester + LVA number
  (`2026W318008`, also combined groups like `2026W335014/5/22/23/26/30`), which is the key to
  match Moodle courses with KUSSS courses and Drift subjects. Files come from the course pages
  (`/mod/resource/`, `/mod/folder/`), not from AJAX.
- **KUSSS pages to read:** `listmystudentlvas.action` (my courses), `timetable-start.action`,
  `ical-multi-form-sz.action` (iCal export), `szexaminationlist.action` (exams, also where exam
  registration happens), `assignment-results.action` (my registrations), `gradeinfo.action`
  (grades), `steopinfo.action`, `coursecatalogue-start.action` (course search/registration).
- **Never touch:** `disenroll-study.action` is labelled "Abmelden" but **de-registers from the
  degree programme**. The KUSSS client gets an allowlist of pages/actions; everything else is
  refused in code.
- **Server consequence:** Drift's image needs Chromium (Playwright) for the login step, or a small
  separate "jku-login" container. Login once, then reuse the cookies with plain HTTP until they
  expire. Note for Windows dev: install Playwright browsers from a normal terminal.

## Phase 1: foundations in Drift

**Status (2026-12-12): built.** Secret store, two-factor login, scheduler with run log, Web Push and
the study tables are in. Not yet: the connection test button and "last sync" (they need the JKU
login from Phase 3), the minute-level registration watcher (Phase 4), and API/UI for the study
tables (they get filled and shown from Phase 3 on).

- **Secret store.** Encrypted credentials (Fernet, key from a new env var `CREDENTIALS_KEY`,
  separate from `SECRET_KEY`). Settings → *Connections* page: JKU login, test button, last sync.
  Backups never contain decrypted secrets.
- **Stronger Drift login.** Drift then guards a university account and LearnHarness, so add TOTP
  as a second factor to the Drift login.
- **Scheduler.** Periodic jobs on top of the existing `JobRunner` (nightly sync, minute-level
  polling for automatic registrations), with a sync log visible in the UI.
- **Notifications.** Web Push for the PWA (registration opened / succeeded / failed, new material,
  deadline tomorrow, new grade).
- **Data model.** `semesters`, `courses` (LVA number, type, ECTS, linked `subject`), `events`
  (lectures, exams, deadlines; source + external id), `grades`, `registrations`
  (target, mode `confirm|auto`, status, attempts log). Every synced row keeps `source` +
  `external_id` so re-syncs update instead of duplicating. Synced data never touches
  `node_progress`, `notes`, `attempts`.

## Phase 2: LearnHarness as a service

**Status (2026-12-12): built.** Deployment image (`deploy/learnharness/`), access gate (forward-auth
plus one-time handoff), "Plan with LearnHarness" with import through the normal preview, "Learn
with LearnHarness" / "Practise" per topic. Drift pulls the result over HTTP instead of a
LearnHarness plugin (see decisions, 2026-12-12). Course PDFs readable by LearnHarness, chosen per
session (2026-12-14). Not yet: topic status and flashcards flowing back from LearnHarness.

- **Deployment.** Second Coolify app (e.g. `lh.glaucus.at`), volume for `LH_DATA_DIR`, Drift's
  uploads mounted read-only so LearnHarness can read course PDFs by path.
- **Access gate.** Traefik forward-auth to a new Drift endpoint that checks the Drift session;
  without it LearnHarness is open to the internet. Settle cookie scope (subdomain) in this step.
- **Bridge plugin `drift-bridge`** (LearnHarness plugin, AGPL) + a Drift API token:
  - *Create plan with LearnHarness* (subject page): opens a LearnHarness session seeded with the
    subject, the exam date, the course materials and the goal. LearnHarness probes what you know
    and builds the dependency plan. The bridge converts the plan to Drift's plan format and sends
    it to Drift's existing import **preview** (diff, then you apply). Drift's scheduler then
    spreads it over the days to the exam as today.
  - *Learn with LearnHarness* (topic panel): opens a teaching or practice session for that
    topic, with the topic's notes and linked exercises as context.
  - *Back to Drift*: finished sessions set the topic status; knowledge-graph propositions are
    linked to Drift topics; LearnHarness can propose flashcards that land in Drift's FSRS deck
    (Drift stays the one place for spaced repetition).
- Existing Drift AI features (PDF exercise extraction, flashcards, formulas) stay on the
  Anthropic API key for now; moving them to the CLI is a later, separate decision.

## Phase 3: JKU sync (read)

**Status (2026-12-12): built.** Task `jku_sync` (every 6 h, or "Sync now" on the Studies page):
courses, timetable and exam dates (KUSSS iCal), registered exams, grades with ECTS and average,
Moodle deadlines and file lists (PDFs added to a subject on demand). Studies page, deadlines on the dashboard and the
subject page. See decisions, 2026-12-12. Not yet: Moodle folders and announcements.

- **Login service.** SSO session handling, re-login on expiry, low request rate, clear error when
  the password changed.
- **KUSSS → Drift.** Current-semester courses become (or link to) Drift subjects; timetable and
  exam dates become events; a confirmed exam date sets the plan's exam date. Grades and ECTS feed
  a degree-progress view (average, ECTS per semester).
- **Moodle → Drift.** Courses matched to subjects; new files downloaded into the subject's
  documents (content-addressed, so duplicates are free), with a prompt to extract exercises or
  update the plan; assignments, quizzes and calendar events become deadlines; announcements
  shown per course.
- **Robustness.** Parsers tested against saved, anonymised HTML fixtures; a parse failure stops
  that sync step and reports it instead of writing partial data.

## Phase 4: registrations (write)

Status: **4a (exams) done** (2026-12-13): exam dates with windows in the sync, confirm mode,
test run, auto mode. 4b (course registration) waits for the next registration period.

- **Overview.** Open course and exam registrations with dates, places, deadlines and status.
- **Confirm mode (default).** One click in Drift, a dialog states exactly what will be registered
  (course/exam, date, slot), Drift submits and then reads the status back from KUSSS.
- **Auto mode (opt-in per registration).** You mark the exact target in advance. Shortly before
  registration opens, Drift polls tightly, submits at opening, verifies by reading back, retries a
  bounded number of times, and sends a push notification with the result.
- **Safety rules.** Only exact matches (no "closest" slot), never deregister automatically,
  dry-run for testing, every action logged with the KUSSS response.

## Phase 5: the hub UI

Status: **done** (2026-12-14): plans can be paused or finished, subjects created from courses;
new navigation, Today page, Exams page; subject pages with tabs, semester course cards; calendar.

- Dashboard *Today*: lectures, deadlines, due flashcards, scheduled topics, suggested
  LearnHarness session.
- Semester view and calendar (all events, filter by course), degree progress (ECTS, grades).
- Per-course page combining the Drift subject, Moodle material and announcements, KUSSS data and
  LearnHarness sessions.
- **Drift is the study hub, not a learning app with a "Studies" tab.** Restructure navigation and
  the home screen around the semester (courses, dates, grades); the Studies page is a stopgap.
- **Subjects from courses.** Create a Drift subject directly from a KUSSS course (title, colour,
  link to the course and its Moodle files in one step), also for several courses at once.
- **Pause or close a plan.** A learning plan can be paused or marked finished without every topic
  done, so it drops out of *Today* (and its schedule) instead of crowding it.
- **Learning moves to LearnHarness.** Practice, exercises and learning sessions run primarily
  through LearnHarness. PDF extraction and Drift's own exercise practice stay as they are for now
  (no removal); new work goes into the LearnHarness path, and the UI leads there first.

## Risks and open points

- **Terms of use.** Automated access to KUSSS/Moodle and automatic registration: check JKU's IT
  usage rules before Phase 4. Keep it personal and low-rate.
- **MFA** at JKU (spike 2).
- **Scraping breaks** when JKU changes its pages; fixtures and loud failures limit the damage.
- **Claude subscription on a server.** Personal use with your own token; LearnHarness notes it
  cannot guarantee subscription-only billing. Watch usage.
- **LearnHarness moves fast** (daily commits). Pin a release, update deliberately.
- **Secrets on the server.** University password encrypted at rest, key only in Coolify env,
  Drift protected with a second factor.

## Order

Phase 0 (both spikes) → Phase 1 → Phase 2 and Phase 3 in parallel → Phase 4 → Phase 5.
Each phase ends deployed on `study.glaucus.at` and usable on its own.
