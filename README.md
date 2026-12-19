# RosterIQ - Smart Workforce & Roster Management System
*Intelligent Workforce Planning. Conflict-Free Scheduling.*

RosterIQ extends the original roster project (SQLAlchemy + SQLite + scheduler modules) with a validated scheduling
engine, a FastAPI backend and a light-theme Streamlit dashboard. **The existing database, including all 719 January 2027
roster entries, is preserved** (see [Database preservation](#database-preservation)).

![Dashboard](docs/screenshots/01_dashboard.png)

## Quick start

Windows PowerShell:
```powershell
cd "path\to\Smart Roster Management System Assignment"
python -m venv venv
.\venv\Scripts\Activate.ps1          # if blocked:  Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
Copy-Item .env.example .env            # optional
streamlit run frontend/app.py          # UI  -> http://localhost:8501
uvicorn backend.main:app --reload      # API -> http://localhost:8000/docs   (optional, separate window)
pytest                                 # run the tests (uses a temporary copy of the database)
python tools\diagnose.py 2027 1        # explain every conflict and coverage gap of a month (read-only, writes CSVs)
```
macOS / Linux: same commands with `source venv/bin/activate` and `cp`.

* **Login:** choose a role on the login page - see [Login, roles and permissions](#login-roles-and-permissions).
* On start-up the app runs `database/migrate.py`, an *additive, idempotent* migration. If it has to change the schema it first
  copies `roster.db` into `backups/`.
* **Do not run** the legacy `seed_*.py`, `cleanup_pods.py`, `rename_brands.py` or `init_db.py` scripts against the live database -
  they were used to build the original data and may recreate or alter records.

## Login, roles and permissions
The login page has a **Role** dropdown with exactly two options: **Admin** and **Employee**. The selected role is checked against the real account - the
dropdown alone never grants anything.

| Role | How to sign in | What it can do |
|---|---|---|
| **Admin** | Role *Admin*, username + password. Only two accounts are authorised: `sani` / `sani@123` and `yatin` / `yatin@123`. | Everything: employees, brands, processes, pods, availability, leaves (approve/reject), backups, roster generate/edit/publish/lock, conflicts and coverage, reports, settings. |
| **Employee** | Role *Employee*, type **your name** exactly as in the employee list (no password). If two employees share a name you are also asked for your registered email. Inactive employees and unknown names are rejected. | Own profile, own roster / weekly offs / approved leave, submit own leave requests, see their status and notifications. Nothing else. |

* Admin passwords are stored only as salted PBKDF2 hashes (the source contains hashes, never the passwords); they are provisioned idempotently at start-up
  (no duplicates, any other account is deactivated, existing rows with the same username are reconciled).
* Employee sessions are linked to the real employee id and can never become Admin. Permissions are enforced in the backend services and API, not only by hiding pages.
* An employee can never approve or reject leave; leave requests start as *Pending* and every submit/approve/reject is written to `leave_audit`.

## Features

| Area | What it does |
|---|---|
| Dashboard | Employees / brands / processes / pods, assignments, coverage %, conflicts, gaps, backup counts, interactive Plotly charts. Every number is computed from the DB. |
| Employees | Search/filter, add, edit, pod, primary processes, weekly offs, backup roles, delete-with-confirmation (history is kept by deactivating). |
| Brands & Processes | CRUD, per-weekday minimum staff, working days, public-holiday rule, close/reopen processes. |
| Pods | Pod leads, members, pod-wise roster calendar. |
| Availability & Leave | Weekly availability grid, leave requests + approve/reject, public holidays (all-brand or brand-specific), comp-offs. |
| Backup Resources | `Pending Training` / `Active` / `Inactive`, emergency reserves, duplicate prevention. **Only Active backups are scheduled; nothing is auto-activated.** |
| Roster | Month/year picker, Draft → Published workflow, safe generation, calendar, list, daily assigned/unassigned view, filters, validated manual edits, audit history. |
| Conflict & Coverage Center | Every violation with employee, brand, process, date and exact reason; gap explanations; eligible alternatives; one-click validated fixes. |
| Reports | Employee / brand / process-coverage / pod / monthly roster / conflicts / gaps; CSV, Excel, PDF, full workbook. |
| Settings | Rest rule (max consecutive working days), backup/reserve switches, preferences, DB info + snapshot, user management. |
| Security | Two roles (Admin / Employee), two authorised admin accounts (PBKDF2 hashes), name-based employee login linked to the real employee record, permissions enforced in the service layer *and* the API, signed API tokens. |

### Scheduling rules (all enforced in one place: `scheduler/context.py`)
An employee can be rostered on a process/date only if: the employee is active; the process and brand are open; the process works that weekday and
is not closed by a public holiday; it is not the employee's weekly off; no *approved* leave or comp-off covers the date; the employee is a primary
for the process or an **Active** backup; they are not already on a different brand that day; and the assignment does not exceed the
max-consecutive-days rest rule (default 6, configurable). Generation, conflict detection, coverage analysis and manual-edit validation all use the same
rules, so they cannot disagree.

### Roster safety
* **Published rosters are never changed** - not by generation, regeneration, edits or removals (unpublish first; admin only).
* `Fill missing coverage` (default) only adds entries → running it twice creates no duplicates.
* `Regenerate` needs explicit confirmation, takes a DB snapshot, removes only auto-generated entries of a Draft month and keeps manual edits.
* Generation runs in one transaction and rolls back on error; unresolved gaps are reported, never hidden.
* Publishing is blocked while conflicts exist.

## Architecture

```
frontend/   Streamlit UI (app.py = login + navigation; views/*.py = 10 pages; ui.py = theme & helpers)
backend/    FastAPI app (main.py, routers.py = endpoints + role checks, schemas.py = Pydantic validation)
services/   Business services shared by UI and API: crud.py, reports.py (+exports), auth.py, common.py
scheduler/  Scheduling engine: context.py (rules), validation.py (conflicts/coverage), roster_generator.py, roster_ops.py (edit/publish/audit)
            + original modules kept: eligibility.py, coverage.py, backup_resource.py, roster_gap_analysis.py, weekly_off_adjustment.py
database/   db.py (engine/session, .env), models.py (ORM), migrate.py (safe additive migration + snapshots)
tests/      pytest suite (runs on a temporary DB copy)
backups/    roster_pre_rosteriq_original.db - untouched copy of the database exactly as received
```
UI and API are two front-ends over the same services (business logic is never in the UI). The Streamlit app calls the services directly, so a
single process is enough to deploy; the API is provided for integrations and documented by Swagger.

## Database schema

Existing tables (unchanged data): `pods`, `employees`, `brands`, `processes`, `assignments` (primary), `availability` (weekly offs),
`leaves`, `public_holidays`, `comp_offs`, `coverage_rules`, `process_working_rules`, `roster_entries`, `backup_assignments` (separate from primary).

Added by RosterIQ (additive only):

| Change | Purpose |
|---|---|
| `employees/brands/processes.is_active` | close/deactivate instead of destroying history |
| `roster_entries.source` (`Primary`/`Backup`/`Manual`) | how an entry was created |
| `backup_assignments.is_emergency_reserve`, `created_at` | reserve pool |
| `roster_periods` (unique year+month) | Draft / Published status per month |
| `roster_audit` | history of generate / edit / add / remove / publish |
| `users` | accounts and roles |
| `app_settings` | scheduling configuration (rest rule etc.) |
| indexes + unique indexes on `availability(employee_id, weekday)`, `coverage_rules(process_id)`, roster date indexes | integrity + speed |

Foreign keys are enforced (`PRAGMA foreign_keys=ON`). Existing constraints are kept, e.g. one roster row per employee+process+date.

### Database preservation
`database/migrate.py` only creates tables, adds columns/indexes and inserts default settings. Verified: all 13 original tables are **row-for-row identical**
(30 employees, 10 brands, 30 processes, 3 pods, 719 roster entries, ...) - this is also an automated test (`tests/test_database.py`).
The January 2027 roster was assigned the status **Draft** (the original database had no status), so it is not locked; publish it when you are ready.

## REST API (Swagger at `/docs`)
`POST /auth/login` with `{"role": "Admin"|"Employee", "username": ..., "password": ...}` → `Authorization: Bearer <token>`.
Admin = every endpoint. Employee = only `/me/*` (own profile, roster, leaves, notifications) plus read-only `/holidays`.
There is no registration endpoint.

| Group | Endpoints |
|---|---|
| Dashboard | `GET /dashboard?year&month`, `GET /health`, `GET/PUT /settings`, `GET /auth/admins` |
| Employees | `GET/POST /employees`, `GET/PUT/DELETE /employees/{id}`, `PUT /employees/{id}/assignments`, `GET/PUT /employees/{id}/availability`, `GET /availability` |
| Brands / Processes / Pods | `/brands`, `/processes` (+ `PUT /processes/{id}/rules`), `/pods` - full CRUD |
| Leaves, holidays, comp-offs | `/leaves` (+ `/{id}/approve`, `/{id}/reject`), `/holidays`, `/comp-offs` (+ approve/reject) |
| Employee self-service | `GET /me/profile`, `GET /me/roster?year&month`, `GET/POST /me/leaves`, `GET /me/notifications` |
| Backups | `GET/POST /backups`, `PUT /backups/{id}/status`, `PUT /backups/{id}/reserve`, `DELETE /backups/{id}` |
| Roster | `POST /roster/generate`, `GET /roster`, `GET /roster/period`, `GET /roster/conflicts`, `GET /roster/coverage`, `GET /roster/alternatives`, `POST /roster/validate`, `POST/PUT/DELETE /roster/entries`, `POST /roster/publish`, `POST /roster/unpublish`, `POST /roster/reconcile`, `GET /roster/backup-recommendations`, `GET /roster/audit` |
| Reports | `GET /reports/{employee\|brand\|process\|pod\|roster}?year&month&format=csv\|xlsx\|pdf\|json` |

Status codes: 200/201 success · 400 business-rule violation · 401/403 auth · 404 not found · 409 conflict (body lists each conflict reason) · 422 invalid input.

## Configuration (`.env`)
See `.env.example`: `DATABASE_URL`, `AUTH_ENABLED`, `ROSTERIQ_ADMIN_USER/PASSWORD`, `SECRET_KEY`, `TOKEN_TTL_SECONDS`. No credentials are stored in the code.
Scheduling configuration (rest rule, backup use, publish-with-gaps) lives in the database and is editable in *Settings*.

## Testing
`pytest` runs 101 tests on a temporary copy of `roster.db` (your real database is never touched): DB preservation, CRUD, leaves/availability,
backups, generation/duplicates/regeneration/publish locking, rest rule, all conflict types, manual edit validation + audit, coverage gaps,
API status codes + auth/roles, CSV/Excel/PDF exports, dashboard numbers. See `docs/TEST_RESULTS.md`.

## Deployment
The app is *prepared* for deployment but **has not been deployed** (no public URL has been verified).

**Streamlit Community Cloud (simplest):** push the project to GitHub → New app → main file `frontend/app.py` → Python deps from `requirements.txt`.
Note: its filesystem is ephemeral, so changes made in the app are lost on restart - use a platform with a persistent disk.
Only SQLite has been implemented and tested; the migration script uses SQLite syntax, so PostgreSQL/MySQL are **not** supported without extra work.

**Render / Railway / any VM:** build `pip install -r requirements.txt`; start UI `streamlit run frontend/app.py --server.port $PORT --server.address 0.0.0.0`;
optional API `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`. Mount a persistent disk for `roster.db`, set `AUTH_ENABLED=true`, `SECRET_KEY`.
