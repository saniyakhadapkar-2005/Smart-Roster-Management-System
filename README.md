# RosterIQ - Smart Workforce & Roster Management System

*Intelligent Workforce Planning. Conflict-Free Scheduling.*

RosterIQ extends the original roster project (SQLAlchemy + SQLite + scheduler modules) with a validated scheduling engine, a FastAPI backend and a light-theme Streamlit dashboard. **The existing database, including all 719 January 2027 roster entries, is preserved** (see [Database preservation](#database-preservation)).

![Dashboard](docs/screenshots/01_dashboard.png)

## Quick start

**Windows PowerShell:**

```powershell
cd "path\to\Smart Roster Management System Assignment"
python -m venv venv
.\venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run frontend/app.py        # UI -> http://localhost:8501
uvicorn backend.main:app --reload    # API -> http://localhost:8000/docs (optional, separate window)
pytest                               # run tests (uses a temporary copy of the database)
python tools\diagnose.py 2027 1      # explain conflicts and coverage gaps (read-only, writes CSVs)
```

**macOS / Linux:** Use the same commands with `source venv/bin/activate` and `cp .env.example .env`.

- **Login:** Choose a role on the login page. See [Login, roles and permissions](#login-roles-and-permissions).
- On startup, the app runs `database/migrate.py`, an additive, idempotent migration. If it needs to change the schema, it first copies `roster.db` into `backups/`.
- **Do not run** the legacy `seed_*.py`, `cleanup_pods.py`, `rename_brands.py` or `init_db.py` scripts against the live database. They were used to build the original data and may recreate or alter records.

## Login, roles and permissions

The login page has a **Role** dropdown with exactly two options: **Admin** and **Employee**. The selected role is checked against the actual account. Selecting a role alone never grants permissions.

| Role | How to sign in | What it can do |
|---|---|---|
| **Admin** | Select *Admin* and enter an authorised admin username and password. Only authorised administrator accounts can access this role. Credentials must be kept private and must never be published in the repository. | Manage employees, brands, processes, pods, availability, leaves (approve/reject), backups, roster generation/editing/publishing/locking, conflicts, coverage, reports and settings. |
| **Employee** | Select *Employee* and enter your **name** exactly as listed in the employee records. If two employees share a name, you are also asked for your registered email. Inactive employees and unknown names are rejected. | View own profile, roster, weekly offs and approved leave; submit own leave requests; view request status and notifications. No administrative permissions. |

- Admin passwords are verified using salted PBKDF2 hashes. Never publish plaintext passwords or password hashes in documentation or source repositories.
- Employee sessions are linked to the real employee ID and can never become Admin.
- Permissions are enforced in backend services and the API, not only by hiding pages.
- An employee can never approve or reject leave. Leave requests start as *Pending*, and every submit/approve/reject action is written to `leave_audit`.

## Features

| Area | What it does |
|---|---|
| Dashboard | Employees, brands, processes, pods, assignments, coverage percentage, conflicts, gaps, backup counts and interactive Plotly charts. Every number is computed from the database. |
| Employees | Search/filter, add, edit, pod, primary processes, weekly offs, backup roles and delete-with-confirmation (history is kept by deactivating). |
| Brands & Processes | CRUD, per-weekday minimum staff, working days, public-holiday rules, close/reopen processes. |
| Pods | Pod leads, members and pod-wise roster calendar. |
| Availability & Leave | Weekly availability grid, leave requests with approve/reject, public holidays (all-brand or brand-specific), comp-offs. |
| Backup Resources | `Pending Training` / `Active` / `Inactive`, emergency reserves and duplicate prevention. **Only Active backups are scheduled; nothing is auto-activated.** |
| Roster | Month/year picker, Draft → Published workflow, safe generation, calendar, list, daily assigned/unassigned view, filters, validated manual edits and audit history. |
| Conflict & Coverage Center | Every violation with employee, brand, process, date and exact reason; gap explanations; eligible alternatives; validated fixes. |
| Reports | Employee, brand, process-coverage, pod, monthly roster, conflicts and gaps; CSV, Excel, PDF and full workbook exports. |
| Settings | Rest rule (maximum consecutive working days), backup/reserve switches, preferences, DB information and snapshots, user management. |
| Security | Admin and Employee roles, authorised administrator accounts, name-based employee login linked to the real employee record, service-layer and API permission checks, signed API tokens. |

### Scheduling rules

All scheduling rules are enforced in one place: `scheduler/context.py`.

An employee can be rostered on a process/date only if:

1. The employee is active.
2. The process and brand are open.
3. The process works on that weekday and is not closed by a public holiday.
4. It is not the employee's weekly off.
5. No approved leave or comp-off covers the date.
6. The employee is a primary resource for the process or an **Active** backup.
7. The employee is not already assigned to a different brand on that day.
8. The assignment does not exceed the maximum-consecutive-days rest rule (default: 6, configurable).

Generation, conflict detection, coverage analysis and manual-edit validation all use the same rules, so they cannot disagree.

### Roster safety

- **Published rosters are never changed** by generation, regeneration, edits or removals. Unpublish first; Admin only.
- `Fill missing coverage` (default) only adds entries. Running it twice creates no duplicates.
- `Regenerate` requires explicit confirmation, takes a DB snapshot, removes only auto-generated entries of a Draft month and keeps manual edits.
- Generation runs in one transaction and rolls back on error. Unresolved gaps are reported, never hidden.
- Publishing is blocked while conflicts exist.

## Architecture

```text
frontend/   Streamlit UI (app.py = login + navigation; views/*.py = 10 pages; ui.py = theme & helpers)
backend/    FastAPI app (main.py, routers.py = endpoints + role checks, schemas.py = Pydantic validation)
services/   Business services shared by UI and API: crud.py, reports.py (+exports), auth.py, common.py
scheduler/  Scheduling engine: context.py (rules), validation.py (conflicts/coverage),
            roster_generator.py, roster_ops.py (edit/publish/audit)
            Original modules kept: eligibility.py, coverage.py, backup_resource.py,
            roster_gap_analysis.py, weekly_off_adjustment.py
database/   db.py (engine/session, .env), models.py (ORM), migrate.py (safe additive migration + snapshots)
tests/      pytest suite (runs on a temporary DB copy)
backups/    roster_pre_rosteriq_original.db - untouched copy of the database exactly as received
```

UI and API are two front-ends over the same services. Business logic is never implemented in the UI. The Streamlit app calls the services directly, so a single process is enough to deploy. The API is provided for integrations and documented by Swagger.

## Database schema

**Existing tables (original data preserved):**

`pods`, `employees`, `brands`, `processes`, `assignments` (primary), `availability` (weekly offs), `leaves`, `public_holidays`, `comp_offs`, `coverage_rules`, `process_working_rules`, `roster_entries`, `backup_assignments` (separate from primary).

**Added by RosterIQ (additive only):**

| Change | Purpose |
|---|---|
| `employees/brands/processes.is_active` | Close/deactivate instead of destroying history. |
| `roster_entries.source` (`Primary` / `Backup` / `Manual`) | Records how an entry was created. |
| `backup_assignments.is_emergency_reserve`, `created_at` | Reserve pool. |
| `roster_periods` (unique year + month) | Draft / Published status per month. |
| `roster_audit` | History of generate / edit / add / remove / publish. |
| `users` | Accounts and roles. |
| `app_settings` | Scheduling configuration (rest rule etc.). |
| Indexes and unique indexes on `availability(employee_id, weekday)`, `coverage_rules(process_id)` and roster date indexes | Integrity and speed. |

Foreign keys are enforced (`PRAGMA foreign_keys=ON`). Existing constraints are kept, e.g. one roster row per employee + process + date.

### Database preservation

`database/migrate.py` only creates tables, adds columns/indexes and inserts default settings.

Verified: all 13 original tables are **row-for-row identical** (30 employees, 10 brands, 30 processes, 3 pods, 719 roster entries, etc.). This is also covered by the automated test `tests/test_database.py`.

The January 2027 roster was assigned the status **Draft** (the original database had no status), so it is not locked. An Admin can publish it when ready.

## REST API

Swagger documentation is available at `/docs`.

`POST /auth/login` accepts a role and the relevant login credentials and returns an authorization bearer token.

Example request:

```json
{
  "role": "Admin",
  "username": "your_admin_username",
  "password": "your_admin_password"
}
```

Use the returned token in the `Authorization: Bearer <token>` header.

- Admin: administrative endpoint access.
- Employee: only `/me/*` (own profile, roster, leaves and notifications) plus read-only `/holidays`.
- There is no public registration endpoint.

| Group | Endpoints |
|---|---|
| Dashboard | `GET /dashboard?year&month`, `GET /health`, `GET/PUT /settings`, `GET /auth/admins` |
| Employees | `GET/POST /employees`, `GET/PUT/DELETE /employees/{id}`, `PUT /employees/{id}/assignments`, `GET/PUT /employees/{id}/availability`, `GET /availability` |
| Brands / Processes / Pods | `/brands`, `/processes` (including `PUT /processes/{id}/rules`), `/pods` - full CRUD |
| Leaves, holidays, comp-offs | `/leaves` (including `/{id}/approve`, `/{id}/reject`), `/holidays`, `/comp-offs` (including approve/reject) |
| Employee self-service | `GET /me/profile`, `GET /me/roster?year&month`, `GET/POST /me/leaves`, `GET /me/notifications` |
| Backups | `GET/POST /backups`, `PUT /backups/{id}/status`, `PUT /backups/{id}/reserve`, `DELETE /backups/{id}` |
| Roster | `POST /roster/generate`, `GET /roster`, `GET /roster/period`, `GET /roster/conflicts`, `GET /roster/coverage`, `GET /roster/alternatives`, `POST /roster/validate`, `POST/PUT/DELETE /roster/entries`, `POST /roster/publish`, `POST /roster/unpublish`, `POST /roster/reconcile`, `GET /roster/backup-recommendations`, `GET /roster/audit` |
| Reports | `GET /reports/{employee\|brand\|process\|pod\|roster}?year&month&format=csv\|xlsx\|pdf\|json` |

Status codes: 200/201 success · 400 business-rule violation · 401/403 authentication/permission error · 404 not found · 409 conflict (response lists each conflict reason) · 422 invalid input.

## Configuration

See `.env.example` for the supported environment variables.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Database connection. Defaults to the local SQLite database `roster.db`. |
| `AUTH_ENABLED` | Enables or disables login. Keep `true` for normal use and deployment. |
| `SECRET_KEY` | Secret used for signing API tokens. Set a long, random value and keep it private. |
| `TOKEN_TTL_SECONDS` | API token lifetime in seconds. |

**Security notes:**

- Never commit `.env` to GitHub.
- Never publish administrator passwords, password hashes, API tokens or secret keys.
- Use private environment variables for deployment secrets.
- Do not disable authentication on a public deployment.

Scheduling configuration (rest rule, backup use, publish-with-gaps) lives in the database and is editable in *Settings*.

## Testing

`pytest` runs 101 tests on a temporary copy of `roster.db`. The real database is not modified by the test suite.

Coverage includes:

- Database preservation
- CRUD operations
- Leaves and availability
- Backup resources
- Roster generation, duplicate prevention, regeneration and publishing locks
- Rest rules
- Conflict types
- Manual-edit validation and audit history
- Coverage gaps
- API status codes and authentication/roles
- CSV, Excel and PDF exports
- Dashboard calculations

See `docs/TEST_RESULTS.md`.

## Deployment

The RosterIQ application is publicly deployed on Render.

**Live Application:** https://smart-roster-management-system-couc.onrender.com

**GitHub Repository:** https://github.com/saniyakhadapkar-2005/Smart-Roster-Management-System

### Start the Streamlit Application

```bash
pip install -r requirements.txt
streamlit run frontend/app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true
```

### Render Configuration

- Build Command: `pip install -r requirements.txt`
- Start Command: `streamlit run frontend/app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`
- Authentication: Enabled
- Administrator credentials: Configured through private environment variables.

### Deployment Considerations

- The application is hosted on Render Free.
- The free filesystem is ephemeral. SQLite database changes may be lost after a restart or redeployment.
- A persistent storage solution is recommended for production use.
- Keep `.env`, administrator credentials, password hashes and secret keys private.
- Only SQLite has been implemented and tested. PostgreSQL/MySQL require additional database and migration work.
