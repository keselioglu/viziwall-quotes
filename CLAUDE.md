# Viziwall ERP (viziwall-quotes)

Internal quotation / customer / event tool for Viziwall (LED screen rental).
FastAPI + SQLAlchemy + Alembic backend, React 19 + Vite + TypeScript frontend, shipped as one
Docker image (frontend built into `static/`), deployed on Railway at admin.viziwall.com.

## Layout
- `backend/app/` — `main.py` (FastAPI app), `routers/` (auth, customers, events, products,
  quotations), `models/models.py`, `schemas/schemas.py`, `pdf.py` (WeasyPrint quotation PDF from
  `templates/quotation.html`), `quote_numbering.py`, `auth.py` (JWT).
- `backend/alembic/versions/` — migrations. Every model change needs a new migration.
- `backend/scripts/` — one-off data import/migration scripts. Do NOT run them.
- `frontend/src/` — `pages/`, `api/` (axios client + endpoints), `auth/`, `components/`.
- `scripts/` (repo root) — owner-run local tools, e.g. `backup.ps1` (see Backups).

## Check commands (run these before committing; all must pass)
Run from a clean copy of the repo. They use a throwaway SQLite DB, never the real one.

```powershell
# backend: app imports and all migrations apply on an empty DB
cd backend
$env:DATABASE_URL = "sqlite:///./_check.db"; $env:SECRET_KEY = "test"
python -c "import app.main"
python -m alembic upgrade head
Remove-Item _check.db

# frontend: install (inside this checkout only), type-check + build, lint
cd ../frontend
npm ci --no-audit --no-fund
npm run build
npm run lint
```

There is no automated test suite yet. If you add backend tests, use pytest with a temporary
SQLite DB (httpx is not installed, so FastAPI's TestClient needs it added to requirements first).
Lint currently has 2 known warnings (AuthContext.tsx, QuotationEditorPage.tsx); don't add new ones.

## Health checks

`health_checks.json` (in this folder) lists what must keep working. Dev Manager runs every check daily at
11:00 (`C:\Git\devmanager\health_check.py`, Task Scheduler `DevManager_DailyHealthCheck`): a failing check
opens a Dev Manager task (Backlog, high priority, so the agents fix it) and the owner gets one Telegram
summary. Checks marked `"pre_merge": true` also run before every Dev Manager merge: if one passes on the base
branch but fails on the task branch, the task goes back to the Coder. (Owner, 2026-12-02: "we develop
something but in the near future it gets broken".)

- A new or changed feature (page/tab, endpoint, scheduled job, report, integration) comes with its check in
  `health_checks.json`, in the same task. Give each check a `why`: what the owner loses if it breaks.
- Never weaken, delete or disable a check to make it pass: fix the cause. A feature retired on purpose gets
  `"enabled": false` plus a `"disabled_reason"`.
- Run one check: `python C:\Git\devmanager\health_check.py --project "Viziwall ERP" --check <id> --dry-run`.
  Check kinds (command, http, scheduled_task, file_fresh, log, railway) and fields: the docstring of
  `C:\Git\devmanager\health_check.py`.

What the ERP checks cover: backend tests, one alembic head and the frontend build (all pre_merge); the live
app's /health; admin.viziwall.com redirecting to the Cloudflare (Google Workspace) login; the app refusing
requests that skip Cloudflare (403); and Railway running the latest master (Dev Manager starts each deploy).

## Backups
- **In-app download**: the Backup page (sidebar) calls the login-protected `GET /api/backup` and
  downloads `viziwall-backup-<yyyyMMdd-HHmmss>.zip` (manifest + one JSON per table, uploaded files
  as base64). It holds all customer data: store it securely.
- **Restore** into a new, EMPTY database only (the script refuses if the target has data), from
  `backend/`: `python scripts/restore_backup.py <backup.zip> sqlite:///./restored.db --upgrade`
  (`--upgrade` runs `alembic upgrade head` on the target first; a fresh Postgres URL works too).
- **Local copy**: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup.ps1
  [-Destination <dir>] [-Keep 30]` runs `git fetch origin` + `git bundle create --all` into
  `<dest>\code\`, moves `viziwall-backup-*.zip` from `%USERPROFILE%\Downloads` into `<dest>\db\`,
  keeps the newest `-Keep` files per folder and prints a summary. Default dest:
  `%USERPROFILE%\ViziwallBackups`. It never reads `backend/.env` / `backend/dev.db` and never
  touches production. Get the code back from a bundle with `git clone <file>.bundle viziwall-quotes`.
- **Optional daily schedule** (the owner registers it manually; agents must not):
  `schtasks /Create /TN "Viziwall Backup" /SC DAILY /ST 18:00 /TR "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Git\viziwall-quotes\scripts\backup.ps1"`

## Rules
- Production data lives in Railway Postgres. Never connect to it, never put its URL anywhere.
- `backend/.env` and `backend/dev.db` are the owner's local config and data: never read out,
  print, edit, commit or delete them. Use the throwaway `_check.db` above for checks.
- Pushing to `master` may deploy to admin.viziwall.com. Only push work that passes all checks.
- Migrations must work on both SQLite (local) and Postgres (production) — e.g. enum changes need
  the Postgres branch (see `2dfe782ec0e5_fix_quote_status_enum_missing_values_on_.py`).
- Keep `Dockerfile` working: new Python deps go in `backend/requirements.txt`, new native libs in
  the apt list. Keep the base image pinned to bookworm.
- Quotation PDF layout is customer-facing: change `templates/quotation.html` / `pdf.py` only when
  the task asks for it.
- Commit messages: short imperative sentence describing the change (see `git log`).
