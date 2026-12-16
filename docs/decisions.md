# Decisions

Short log of choices made where the brief left room. Newest at the bottom.

## 2026-11-03 — Phase 0/1

**Stack: FastAPI + SQLite + React/Vite SPA in one container.**
Python holds the business logic (plan validation, merge, graph maths, later the PDF pipeline with
PyMuPDF) because that is where the owner is strongest and where the hard parts are best served.
The SPA is built in a Node stage and served as static files by FastAPI; one image, one volume.

**Plan format: flat node list with `parent` + `prerequisites`.**
Flat lists are easier for LLMs to produce correctly and easier to diff/merge by id. Nested
`children` is accepted as input and flattened. Prerequisites carry a `kind` (`required` /
`recommended`) so advisory links don't block "ready to learn".

**Single source of truth for the format.** Pydantic models generate the JSON Schema and the field
reference inside the generation prompt. Adding a field to the model updates both automatically.

**Progress is separate from content.** `node_progress`, `notes`, `attempts` live in their own
tables keyed by node id, which is what makes re-import a pure content update.

**Removed nodes are archived, not deleted, by default.** Deleting is an explicit choice in the
import preview. Archived nodes keep their progress and come back if the id reappears.

**"Ready to learn"** = status `not_started`, all *required* prerequisites done (`understood` or
`mastered`), and the node is a leaf. Grouping nodes (with children) are never "ready" themselves;
they aggregate their children's progress instead.

**Progress percentage is minute-weighted.** `percent = done minutes / total minutes`, where nodes
without an estimate count 30 min and grouping nodes with children count 0. Falls back to node
counts when a plan has no estimates at all. Node counts are shown alongside.

**Embedded exercises and flashcards in plans.** A plan may ship exercises/flashcards per node. They
are merged by `id` (or position). Exercises with logged attempts survive removal from the file.

**Auth: single password, server-side sessions.** Password from `APP_PASSWORD`, compared in
constant time; opaque session tokens (hash stored in SQLite, 30-day sliding expiry) in an
HttpOnly/Secure/SameSite=Lax cookie; 5 failed logins per minute per IP; state-changing API calls
require an `X-Requested-With: fetch` header as a CSRF belt-and-braces. A `users` table exists from
day one so sharing with friends later is an additive change.

**Migrations run on startup** (`alembic upgrade head` in the FastAPI lifespan). No separate
migration step in deployment.

**Mind map layout: compound layered graph (ELK).** Chapters (nodes with children) are rendered as
containers with their topics inside; prerequisite edges flow across containers. Hierarchy edges are
therefore not drawn as lines. Collapsing a container turns it into a single card and re-routes edges
of hidden descendants to it. ELK's `considerModelOrder` options crash on compound graphs and are
not used. Default direction: left→right on desktop, top→bottom on phones (persisted per device).

**ELK is lazy-loaded.** The bundled ELK is ~1.4 MB; the map chunk is only fetched when a plan page
opens.

**Outline view is the default on phones**, the map on desktop. The node panel is a right-side sheet
on desktop and a bottom sheet on phones. The selected node lives in the URL (`?node=ID`) so links
and the back button work.

**UI strings are centralised** (`frontend/src/i18n/en.ts`) with a typed `t()` helper; English for
now, German can be added as a second file.

**Dev-only dependency audit finding** (`minimatch` via `openapi-typescript` → `@redocly/openapi-core`)
is accepted: it is a code-generation tool that never ships to the browser or the server.

## 2026-11-03 — Phase 2 (PDF exercise import)

**Structured output via forced tool use.** Each chunk request forces the `record_exercises` tool
whose `input_schema` is generated from the pydantic `ChunkOut` model (refs inlined). Output is
validated with pydantic; on failure the request is retried once with the validation errors appended.
A second failure fails the job with a readable error.

**Chunking without overlap, stitching with flags.** Pages are sent in chunks of
`EXTRACT_CHUNK_PAGES` (default 8; a 1-page remainder is folded into the previous chunk). Instead of
overlapping pages (which produces duplicates), the model marks `continues_on_next` /
`continues_from_previous`; adjacent flagged exercises with compatible numbers are merged.

**Text PDFs go as PDF, scanned PDFs as JPEG pages.** `inspect_pdf` samples up to six pages; if fewer
than half have a text layer the document is treated as scanned and each page is rendered at ~100 dpi
JPEG. The sub-PDF path keeps the model's text extraction exact; the image path is the fallback.

**Figures are cropped server-side at 200 dpi** from the model's normalised bounding boxes (ordered,
clamped, +1% margin). Bad boxes are reported as notes, never fatal. The review screen lets you draw
a replacement rectangle; the crop goes through the same endpoint.

**Jobs run in-process, one at a time.** An `asyncio` task per job, guarded by a semaphore, progress
written to SQLite after every chunk, cancellation checked between chunks. Jobs that were running
when the process died are marked failed on startup ("start again"). Good enough for one user; a
queue service would be the upgrade path.

**Draft lives on the job.** The review screen autosaves the edited drafts to `extraction_jobs.draft`
(debounced), so a reload or a phone/desktop switch never loses work. Commit turns drafts into
`exercises` rows, links figures to parts by label, filters topic ids to the subject, skips empty
drafts, and clears the draft.

**Uploads are content-addressed per subject** (`uploads/documents/s{subject}-{sha16}.pdf`); the
original filename lives in the database. Re-uploading the same file returns the existing document.
Page previews are cached as PNG under `uploads/pages/`.

**Cost estimate uses a static price table** (prefix-matched on the model id); unknown models show
tokens only.

**PyMuPDF pinned to 1.x.** 2.x pulls in onnxruntime/numpy for layout analysis that this project does
not use (would add ~250 MB to the image).

**Structured outputs instead of forced tool use.** Current models reject `tool_choice: tool/any`
(adaptive thinking). `output_config.format` with a JSON schema gives constrained decoding; the
schema is sanitised to the documented limits (no numeric/string constraints, every property
required with nullable optionals, `additionalProperties: false`).

## 2026-11-03 — Phase 3 (learning loop)

**The schedule is stateless.** `build_schedule` recomputes on every request from the plan, the exam
date and the daily capacity: remaining units (leaf topics or parents with their own estimate) in
prerequisite order, in-progress first, packed day by day at `max(needed, 15)` minutes where
`needed = ceil(remaining / study_days)`; the last day before the exam is a review buffer when there
are more than three days left. Falling behind therefore re-spreads automatically; `behind` is raised
when the needed pace exceeds the capacity instead of silently overflowing past the exam. Without an
exam date the plan is paced by capacity and shows the projected finish date.

**Activity log drives streaks.** Every learning action (status change, attempt, note, study session
≥ 1 min, import, saved exercises) writes an `activity_events` row; streaks are computed per local
day using the browser's timezone offset. A streak counts back from today or yesterday, so an
evening session does not break it before you studied today.

**Weak spots are attempt-based.** Topics ranked by `(failed + 0.5·partial) / attempts` over the last
45 days (topics with no failures are excluded). "Retry these" lists exercises whose *latest* attempt
was failed/partial.

**Exam mix** samples without replacement, weighting failed (3×), partial (2×), untried (1.5×) and
solved (0.6×) exercises, then orders easy → hard. Random/sequential modes are deterministic with a
seed (used in tests).

**One study session at a time.** Starting a session stops any running one; a forgotten timer is
capped at 4 hours on stop. Actual minutes per topic are shown next to the estimate in the node panel.

**Search is SQLite FTS5**, maintained incrementally on writes and fully rebuilt at startup (so older
databases get indexed). LaTeX control sequences are stripped before indexing so "fourier" matches
inside math. Queries are tokenised into quoted prefix terms, so partial words match.

**Command palette (cmdk)** combines navigation, actions and search; `Ctrl/Cmd+K` or `/` open it,
`?` shows the shortcut sheet, `g h / g s / g p` navigate, `m / o / s` switch plan views, and in
practice `h / s / 1 2 3 / n` drive the session.

## 2026-11-03 — Phase 4 (flashcards, generation, backup, PWA)

**FSRS via `py-fsrs` 6**, default parameters, desired retention 0.9, fuzzing on. The full card state
is stored as JSON on the flashcard (`fsrs`) with `due` denormalised and indexed for the queue; every
review is logged (`flashcard_reviews`) and counts as activity. New cards are due immediately. The
four rating buttons preview the next interval (computed without fuzz so they are stable).

**Card sources are tracked** (`plan` / `manual` / `generated`). Plan re-imports still only manage
cards with a plan key; manual and generated cards are never touched by an import.

**Generation uses the same structured-output path as the PDF extractor** (`generation.structured_call`),
with the student's own note for the topic and the existing card fronts passed in to avoid duplicates.
"Similar exercise" produces a variation that keeps structure, difficulty, language and topic links
(`tags: ["generated"]`, source "Variation of …").

**Backup = SQLite online-backup snapshot + uploads (minus the page-preview cache) in one ZIP** with a
manifest. **Restore overwrites the live database's contents through the SQLite backup API** instead
of renaming files — that works with open connections and on Windows — after copying the current
database to `app.db.bak-<stamp>`; uploads are swapped the same way (`uploads.bak-<stamp>`). Migrations
and a search reindex run afterwards so older backups come up to date.

**FTS5 shadow tables are excluded from Alembic autogenerate** (`include_object`), and the search
service recreates the virtual table if it is missing, because SQLite DDL is not transactional and a
failed migration run can leave it half-applied.

**PWA is deliberately minimal**: a web manifest + a hand-written service worker that caches hashed
assets and the app shell for offline start, and never touches `/api`. No background sync; the app
needs the server for data anyway.

## 2026-11-09 — Formula sheet, scratch answers

**Formula sheet is a per-plan table (`formula_entries`), not part of the plan format.** It is the
student's curated artefact (what *they* want on one page before the exam), so imports never touch
it and a topic being archived only unassigns the entry (`node_id` → NULL, shown under "General").
Entries are grouped by topic in tree order; `sort_order` is per topic.

**AI only proposes, never writes.** `POST /api/formulas/harvest` asks Claude for formulas that
*appear in* one exercise's solution or one topic's material (description, objectives, note, linked
solutions) and returns candidates; the UI shows them with checkboxes and only ticked ones are
created (`source = generated`). Rationale: formulas are the one place where a hallucination is
expensive and a human check is cheap. We decided against generated per-topic "lessons" for the same
reason (see conversation 2026-11-09): cheap in tokens, but it competes with the textbook and with
active practice.

**Scratch answer** lives on the attempt (`attempts.answer`) next to the free-form `notes`: the answer
is what the student wrote *before* revealing the solution, notes are the reflection afterwards.

**Schema sanitiser bug fixed**: `_inline_refs` removed every `"title"` key while stripping pydantic's
schema metadata, which also deleted *properties* named `title` (extraction `ExerciseOut.title`,
variations, formula candidates). Only the metadata key is removed now; a test pins this.

## 2026-11-09 — Timer pop-out

**Always-on-top timer via Picture-in-Picture, no desktop wrapper.** Chrome/Edge get Document PiP
(`documentPictureInPicture.requestWindow`): the pill is portalled into the PiP window, the app's
`<style>`/`<link>` tags and the `dark` class are mirrored (plus a `<base>` so relative URLs
resolve), and the in-page pill steps aside while it is open. Safari and Android Chrome fall back to
video PiP fed by a canvas redrawn once a second (display only). Firefox has no programmatic PiP,
so the button is hidden there. PiP needs a user gesture, so "pop out again next time" is done by
dispatching an event from the Start button's click handler while the activation is still fresh;
closing the window by hand while a session runs clears that preference.

## 2026-11-10 — A face for Drift (design pass, stage 1)

Audit first: eleven screens measured at 1440 / 768 / 390 before any change. What it found: the
system font instead of the intended Inter (the CSS asked for Inter's features but never loaded the
face), an indigo accent on every button, tab, badge and link, a border *and* a shadow on every
card, tracked uppercase micro-labels, 10px text, grey text at 3.5:1, and three frame bugs (the plan
header overflowed sideways at tablet width and squeezed its title to nothing, the topic page had no
`h1`, narrow pages did not share an edge with their header).

**The chrome holds no hue; colour is the learner's data.** The mark already carries the palette:
a near-black tile, warm-white lines and three dots in the status hues. So buttons, tabs, nav, links
and focus are ink on warm neutrals (primary by inversion), and the only colours on a screen are
topic status (amber, sky, green: in progress, understood, mastered), the subject's own colour, and
results. Indigo and the violet "ready" glow are gone; "ready" is marked in ink (`ReadyMark`) and,
on the map, by lightness: unlocked topics come forward, blocked ones recede.

**Surfaces are a lightness step, not a line plus a shadow.** Dark: warm near-black ground
(#0e0d0c), cards one step up with no edge, nested panels another step. Light: white sheets with one
hairline on a stone ground. Shadows only on what floats. No backdrop blur anywhere.

**Type:** Inter, self-hosted through `@fontsource-variable/inter` (no CDN: this app is self-hosted
and installable offline). The Google build has no stylistic sets, so the unused `cv11`/`ss01`
settings were dropped; figures are tabular everywhere. Labels are sentence case at 12px; the floor
is 11px; every grey that carries words reaches 4.5:1 on the surface it sits on.

**Status never depends on colour alone** (icon shape plus hue; a hollow ring for untouched).
Difficulty is five drawn pips instead of typed bullet glyphs.

**Shell:** the sidebar sits on the page ground behind one rule; the active item is its label in ink
(plus a neutral pill in light). The phone bar is Home, Subjects, Practice, Cards and More:
flashcards were not reachable from the phone bar before; search, import, theme and settings moved
into More. The plan's four view tabs sit beside the title only from 1024px, below that on their own
row.

**The filled button goes to the screen's job.** "Import plan" was the only filled button on Home
and on a subject page; it is now an outline button there.

Not changed in this stage, on purpose: layouts and flows. Home's recomposition, the map's
readability at first fit, and new features are separate stages.

## 2026-12-12 — Study hub, phase 1: secrets, second factor, scheduler, push

Drift is about to hold a university login that can register and deregister for exams, so the
basics come first.

**Two keys, two purposes.** Stored third-party passwords are encrypted with a key from a separate
`CREDENTIALS_KEY`, not `SECRET_KEY`: the feature stays off until someone sets that key on purpose,
and losing one key does not take the other secret with it. The TOTP seed uses a key derived from
`SECRET_KEY`. Keys are `sha256("drift:<purpose>:<material>")` fed to Fernet. The API never returns a
stored password; a backup carries only ciphertext.

**TOTP from the standard library** (RFC 6238, ±1 step, a code's step is remembered so it cannot be
replayed). No pyotp: the algorithm is 40 lines. Eight single-use recovery codes, stored as
hashes and shown once. A missing code answers `401 code_required` (the password was right, not
counted as a failure); a wrong code counts towards the login rate limit. If the seed cannot be
decrypted (changed `SECRET_KEY`), login says so and points to `scripts/reset_two_factor.py`:
shell access on the server is the recovery path, as it is for `APP_PASSWORD`.

**The scheduler is a loop in the app process**, not cron or a second container: one process, one
SQLite file. `sync_runs` is both the log shown in Settings and the memory of when a task last ran,
so restarts do not trigger catch-up storms. Tasks run in a worker thread, one run per task at a
time; a task with nothing to do raises `SkipRun`. `SCHEDULER_ENABLED=false` turns it off (tests).

**Web Push with a VAPID key made on first use** in `DATA_DIR`, so it survives redeploys and existing
subscriptions stay valid. Subscriptions the push service reports gone (404/410) are deleted.

**Study tables now, filled later.** `courses`, `study_events`, `grades`, `registrations` exist so the
sync code in phase 3 has a fixed target; each synced row has `source` + `external_id` (unique per
user) so a re-sync updates instead of duplicating.

## 2026-12-12 — Study hub, phase 2: LearnHarness as a service

**Drift pulls, no plugin.** The roadmap planned a `drift-bridge` LearnHarness plugin. The HTTP API
already gives everything needed (create a session, send the first message, read `tree`), so Drift
starts sessions and reads the map back itself. Nothing runs inside LearnHarness, nothing has to be
AGPL, and an update of LearnHarness only has to keep `/api/chats` stable. A plugin comes back if
results have to flow the other way during a session (status, flashcards).

**A seeded first message, not a template.** The session starts with what Drift knows: subject,
exam date and days left, the learner's goal, course description, material titles and the topics
already planned. LearnHarness's probe then asks what is missing.

**The map goes through the normal import preview.** Drift converts `tree` (nodes, `from → to`
prerequisite edges) to the plan format and opens the import dialog prefilled. The learner sees the
diff and decides; LearnHarness never writes into Drift directly. The plan id is derived from the
LearnHarness session, so a second import of the same session merges.

**Gate: forward-auth plus a one-time handoff, no shared cookie domain.** Sharing Drift's session
cookie across `*.glaucus.at` would hand it to every service on the domain. Instead Traefik asks
Drift about every request, and the LearnHarness host gets its own host-only cookie through a
redirect with a one-time token (Traefik passes the auth server's non-2xx answer, `Set-Cookie`
included, to the browser). Both are Fernet-encrypted references to the Drift session, so logout
closes LearnHarness too. Drift's own calls use a service header derived from `SECRET_KEY`.

## 2026-12-12 — Study hub, phase 3: reading KUSSS and Moodle

- **Login in a real browser, reading over plain HTTP.** JKU's SSO runs a JavaScript device check,
  so the login happens in headless Chromium (Playwright) exactly as in any browser; nothing is
  faked. The capture spike showed the resulting cookies work for plain HTTP on KUSSS and for
  Moodle's web AJAX, so the browser is used for the login only. Cookies are kept in memory and
  reused until a page says the session ended, then one new login. Chromium lives in Drift's
  image (`playwright install --only-shell`), not in a separate container: one login every few
  hours does not justify another service, and the password never crosses a network.
- **Read only, with an allowlist.** The KUSSS client opens a fixed set of read pages; anything
  else (registrations, and `disenroll-study.action`, which leaves the degree programme) is
  refused in code and covered by a test.
- **A wrong password stops the schedule.** After JKU rejects the login, the task skips until a new
  password is saved: repeated failed logins could lock the JKU account.
- **Sources.** Courses from "Meine LVAs"; timetable and exam dates from the personal KUSSS iCal
  subscription (clean UIDs and time zones, more robust than the timetable HTML; the learner
  creates the subscription once in KUSSS, Drift never does); registered exams from the exam list;
  grades from "Leistungsnachweis". Moodle: enrolled courses, action events (deadlines) and the
  upcoming view, course contents for files. Zoom/BBB slots are skipped (KUSSS has the timetable).
- **Matching.** Moodle shortnames carry semester and LVA numbers (`2026W335014/5/22`,
  `2026W359002-4`); that is the key to KUSSS courses. Courses are linked to a Drift subject by a
  conservative title match (one clear winner or none); a link the learner sets or removes is
  never guessed again (`subject_locked`).
- **What a link does.** A registered exam sets the date on the subject's plans that have none (or
  a past one); it never overrides a date the learner set.
- **Moodle files are listed, not mirrored.** The sync lists each course's files (section, name,
  link to Moodle); a PDF becomes a subject document only when the learner clicks "Add to
  documents" (needs a linked subject; content-addressed, so manual uploads are not duplicated).
  Downloading everything by default filled subjects with material nobody asked for, and the real
  test showed Moodle does not hand out every file the same way.
- **Failure is per step.** Each step parses before it writes; a step that fails is rolled back
  and reported ("Working, with problems"), the others still run. Parsers are tested against
  hand-written, anonymised fixtures in `tests/fixtures/jku/`.
- **No notification flood.** News (new exam date, moved exam, new grade, new deadline, new files on Moodle)
  is pushed only from the second successful sync on.
- **Not yet:** Moodle folders (`mod/folder`), announcements, a degree-plan view against the
  curriculum. Registrations (writing to KUSSS) are phase 4.

## 2026-12-13 — Study hub, phase 4a: exam registration in KUSSS

First time Drift writes to KUSSS. Course registration (4b) follows when the next registration
period opens, so its pages can be captured with real data first.

- **What KUSSS offers.** `szsearchexam.action` (exams of my courses) lists every exam date with
  places, sign-off deadline and registration window. While a window is open the row has a
  checkbox `examreg_action.<id>` and a study-programme select `skz.<id>`; one form posts them with
  a per-page `token` to `examinationreg.action`. Before it opens there is no id, so an exam date's
  identity is `key` = course, term, date, start time (`exam_offers`, filled by the sync).
- **One write, in code.** `JkuSession.register_exam` is the only POST to KUSSS and only to
  `examinationreg.action`, with digit-only ids and a hex token. Signing off
  (`examinationregunreg.action`), course registration and `disenroll-study.action` are not
  reachable. Drift never signs off and never picks a "closest" date.
- **Confirm mode.** The dialog shows exactly what is sent (exam, course, date, place, study
  programme); the request carries the `key` the learner saw. Right before sending, Drift reads
  the registrations (already registered: nothing is sent) and a fresh exam page, requires the
  same `key` with an open checkbox, then posts and reads the registrations back. Only that
  read-back counts as success; KUSSS's message is stored with the attempt.
- **Test run.** The same path without the POST, so the whole chain can be checked against the
  real KUSSS without registering.
- **Auto mode.** Per exam date, armed by the learner. The quiet `jku_autoreg` task checks every
  minute (a skipped run leaves no log row); from two minutes before the window opens it polls the
  exam page every 10 s, registers when the exact date becomes open, gives up 15 minutes after
  the announced opening or after three failed submissions, and sends a push with the result.
- **Log.** Attempts live on the `registrations` row from phase 1 (`log`, `attempts`, `status`).

## 2026-12-14 — Study hub, phase 5a: pausable plans, subjects from courses

- **Plan status** `active | paused | done` (`plans.status`). Only active plans feed Today (due,
  ready, in progress, exam countdown) and weak spots; paused and finished plans keep their
  topics, progress and notes untouched and stay listed (after the active ones, dimmed) on the
  subject. "Done" is the learner's call and may leave topics open. The overall totals still count
  every plan.
- **Subjects from courses.** `POST /study/subjects-from-courses` creates one subject per course
  title (a VL and UE of the same name share one), named after the course, with the next unused
  palette colour, and links the courses (locked against the sync's guessing). A subject that
  already has that name is reused instead of duplicated. Without ids it takes every unlinked
  course of the current semester.

## 2026-12-14 — Study hub, phase 5b: navigation and Today

- **Navigation follows the degree, not the app.** Sidebar: Today, Semester (the former Studies
  page: dates and courses), Exams (registrations and grades, new page); then a "Learn" group
  (Flashcards, Practice); then the subjects. Phone: Today, Semester, Exams, Cards, and More
  (search, Practice, Subjects, import, theme, settings). The Subjects index moved to the section
  label and the More menu: subjects are reached through their course or the list.
- **Today** answers "what now": *Learn next* (one topic per subject with an active plan: due in
  the schedule, else in progress, else ready; nearest exam first; with LearnHarness enabled the
  first card's main action is "Learn" in LearnHarness), *Today and tomorrow* (lectures, exams,
  deadlines from JKU), *To do* (open or armed exam registrations, deadlines in the next 7 days).
  The aside keeps streak, flashcards, plan exam countdowns and totals.
- **Weak spots and retries** left Today for the Practice page, where Drift's own exercises are;
  learning leads with LearnHarness (roadmap, phase 5).

## 2026-12-14 — Study hub, phase 5c: course page and semester view

- **Exam notes** ("Teilprüfung Schaltungstechnik" and the like) are read line by line from the
  title and description cells of the KUSSS exam search, deduplicated, and shown as their own line
  under the exam title: for split exams they are what tells two dates apart.
- **A subject is the course as you learn it.** Its page has four tabs: Overview (linked JKU
  courses with links, exam registrations of those courses, dates), Learn (plans, LearnHarness),
  Material (Moodle files of the courses, your documents) and Practice (exercises). The tab is in
  the URL (`?tab=`); without one, linked subjects open on Overview and others on Learn. The
  route stays `/subjects/:id`: one place per course, no second "course page" to keep in sync.
- **Semester** opens with one card per subject that has courses this semester: LVA numbers,
  ECTS, next date, the most relevant exam (registered, else open, else upcoming) and progress.
  The dates follow; the full course list with linking moved below as "All courses and links".

## 2026-12-14 — Study hub, phase 5d: calendar

- **Calendar** (`/calendar`, in the sidebar between Semester and Exams; on the phone under
  More): a month grid of every JKU date (lectures, exams, deadlines; done deadlines struck
  through), coloured by subject, filterable by subject and with lectures switchable; the
  selected day's entries are listed with the usual event rows (mark done, open in Moodle).
  Month and subject are in the URL (`?m=2027-02&subject=3`).
- Phone shows dots per day and the day's list below; wider screens show chips (exams tinted in
  the subject colour). Weeks start on Monday; the grid is always six weeks.
- `GET /study/events` takes `start` and `end` (with offset, at most 62 days apart) for a range;
  without them it keeps the "next N days" behaviour.

## 2026-12-14 — LearnHarness reads the subject's PDFs

- Drift's **uploads folder only** is bind-mounted into the LearnHarness container at
  `/drift-docs` (not Drift's whole `/data`: the database and encrypted credentials stay out).
  LearnHarness's own file tools are read-only and find and read files the learner names, so
  Drift just names them: sessions list the PDFs as `title: /drift-docs/<path>`
  (`LEARNHARNESS_DOCS_DIR`). Without the setting, only titles are sent, as before.
- **All documents by default, any of them optionally left out.** The start dialog (plan, learn,
  practise) lists the subject's PDFs, all ticked; unticked ones are not mentioned in that session
  (LearnHarness could still reach them on disk, but is not pointed at them). Learn and practise
  sessions now get material too; before, only the planning session got titles. At most 40 per
  session.
- LearnHarness's file access is limited to `/drift-docs` in its seeded settings.
- **In the installed app LearnHarness opens inside Drift** (`/learnharness?u=…`, a framed view
  with a back button and "Open in browser"): a link to another site would leave the standalone
  window for the browser. Only addresses under `LEARNHARNESS_URL` are framed. Both hosts are
  same-site (glaucus.at), so the Lax gate cookie works in the frame. In a normal browser tab
  sessions still open in a new tab.


## 2026-12-16 — Download material to the device

- **Pick what you need, get one file.** The Material tab has a *Download* dialog: the subject's
  PDFs (all ticked) and, below, Moodle PDFs of its courses that are not in Drift yet (unticked).
  Ticked Moodle files are first added to the subject through the normal import (one at a time,
  same KUSSS/Moodle session rules), then everything is saved: one PDF as itself, several as one
  ZIP (`GET /documents/archive?subject_id=&ids=`). A Moodle file that turns out not to be a PDF
  is named in the dialog; the rest still downloads.
- The ZIP is built in a temporary file and deleted after sending; entries are stored, not
  compressed (PDFs barely shrink), named by document title with duplicates numbered. At most 200
  files per ZIP.
- Single PDFs: *Download* in a document's menu and beside Moodle files already added
  (`/documents/{id}/file?download=true`, attachment instead of inline).
