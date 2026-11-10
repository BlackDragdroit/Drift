# Agent notes

Self-hosted learning platform: FastAPI + SQLite backend (`backend/`), React/Vite SPA (`frontend/`).
Read `docs/architecture.md`, `docs/plan-format.md` and `docs/decisions.md` before larger changes.

## Commands

```bash
# backend (uses uv; .env at repo root is picked up)
cd backend && uv sync
cd backend && uv run uvicorn app.main:app --reload --port 8000
cd backend && uv run pytest -q                 # must stay green
cd backend && uv run ruff check . && uv run ruff format .

# frontend
cd frontend && npm install
cd frontend && npm run dev                      # :5173, proxies /api -> :8000
cd frontend && npm run typecheck && npm test && npm run build
cd frontend && npm run lint                     # oxlint; warnings about setState-in-effect for dialog resets are accepted

# regenerate typed API client after changing backend schemas
cd backend && uv run python scripts/export_openapi.py && cd ../frontend && npm run gen:api

# migrations (run automatically at startup)
cd backend && uv run alembic revision --autogenerate -m "..."

# docker
docker build -t learning-platform:local . && docker compose up -d
```

## Conventions

- Business logic lives in `backend/app/services/*` as plain functions; routers stay thin.
- The plan format is defined once in `backend/app/schemas/plan_format.py`; validator, JSON Schema and the generation prompt derive from it. Update `docs/plan-format.md` when it changes.
- Content vs. progress separation: never let an import touch `node_progress`, `notes`, `attempts`.
- UI strings go in `frontend/src/i18n/en.ts` and are used via `t('key')`.
- State-changing API calls need the `X-Requested-With: fetch` header (CSRF guard); the client adds it.
- Log notable decisions in `docs/decisions.md`.
- On Windows, `uvicorn --reload` sometimes hangs after "Reloading..."; restart it manually.

## Design

Tokens and the reasons behind them: `frontend/src/index.css`, `docs/decisions.md` (2026-11-10).

- **The chrome holds no hue.** Ink on warm neutrals; the primary button is primary by inversion (`variant="primary"`, the accent *is* the ink). One filled primary per screen, on the screen's main job; rare actions (import, new subject) are `outline`.
- **Colour is the learner's data only:** topic status (`--status-*`, the three hues of the logo), subject colours (identity dots, progress bars), results and signals (`text-positive / warning / negative / info`). No Tailwind palette classes for these; the one exception is marks drawn on the white PDF page.
- **Surfaces:** `.card` is the resting surface (hairline edge in light, a lightness step and no edge in dark), `.well` is a panel nested in one, `bg-bg-pop` + `shadow-pop` is for what floats (menus, the timer, the map toolbar). Nothing at rest has a shadow; no backdrop blur.
- **Radii:** cards `rounded-xl` (16px), nested `rounded-lg` (12px), fields `rounded-md` (10px); buttons, chips and segmented controls are pills. A segmented control is a `bg-bg-sunken` track with a `bg-bg-active` pill.
- **Type:** Inter, self-hosted (`@fontsource-variable/inter`), weights 400/500/600, nothing under 11px, small labels in sentence case via `.label` (never tracked capitals), tabular figures everywhere. Monospace only for keys/IDs, `Kbd` and Markdown/LaTeX source fields.
- **Marks, not glyphs:** status is shape plus hue (`StatusIcon`, `StatusDot`), "ready" is `ReadyMark` in ink, difficulty is `Difficulty` pips, icons come from lucide.
- **Frame:** every screen has exactly one `h1`; `PageHeader width` equals the page's column so the title and the content share one left edge.
- Look at UI work in both themes at 1440 / 768 / 390 before calling it done.
