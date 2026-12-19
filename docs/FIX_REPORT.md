# RosterIQ - Authentication, Conflict and Coverage Fix Report

## 1. What was actually wrong (confirmed by reproduction, not assumed)

**About the numbers you reported (12 conflicts, 166 gaps, 81.2%).** The database inside the ZIP you uploaded is byte-identical to the one I delivered
and shows, for January 2027: **719 assignments, 0 conflicts, 141 gaps, 83.6% coverage**. I could not reproduce 12 / 166 / 81.2% from those files,
which means your running copy had changed after delivery. I reproduced the *mechanism* instead (below) and added `tools/diagnose.py`, which prints
every conflict and gap of **your** database with its root cause and writes CSVs, so you can see exactly what produces your figures.

| # | Bug / weakness | Evidence | Fix |
|---|---|---|---|
| 1 | **A stored roster was never re-validated when master data changed.** Any later change (approved leave/comp-off, new holiday, weekly-off edit, deactivated employee/process, tighter rest rule) silently turned existing entries into conflicts. | On the uploaded DB: +4 Sunday offs → 38 conflicts; new holiday → 17; deactivate one employee → 65; deactivate one process → 18; max-consecutive 5 → 529. Deleting a holiday also changed gaps/coverage (161 gaps / 81.7%). | New `scheduler/reconcile.py`: replaces each invalid entry with a genuinely eligible employee (primary → Active backup → Active reserve) or removes it so the day becomes an explained gap. Runs automatically after a leave / comp-off approval (Draft months only) and on demand ("Resolve all conflicts"). Published months are never touched. Every change is audited. |
| 2 | Conflicts did not say *why*. | - | Every conflict now has employee name + id, date, brand, process, rule violated and a **root cause**. |
| 3 | **The 141 gaps are real, not a scheduler bug.** | `tools/diagnose.py`: 0 gaps had an available employee or Active backup left unused. All 30 processes have exactly **one** primary employee, there are **0 backup assignments**, so every weekly off (124 gap-days), leave (14) or comp-off (3) of that person is an uncoverable day. | No coverage is fabricated. Gaps now state required staff, eligible, available and unavailable employees (with reasons), whether a trained backup exists, and the root cause. New **Backup Resources → Recommendations** lists genuinely available employees who could cover the most gap days - suggestions only; an admin adds them as *Pending Training* and activates them after training. |
| 4 | Three roles (viewer/manager/admin); a first-run screen and `/auth/bootstrap` let anyone create an Admin; user-management could create admins. | - | Two roles only. Registration removed. Only `sani` and `yatin` can be Admin. |
| 5 | Permissions were enforced only by page visibility and API dependencies. | - | `require_admin` / self-or-admin guards inside the service layer (actor registered per UI run / API request). |
| 6 | Leave: no audit trail; approvals left the roster inconsistent; no rule that nobody approves their own leave. | - | `leave_audit` table, reconcile-on-approval, own-leave approval blocked, employee date validation (no past, no overlap, max 61 days). |
| 7 | Dashboard labelled "Total employees/brands/processes" with *active-only* counts. | - | Total and Active shown separately; every metric tested against independent SQL for each month. |

## 2. Files modified / added
Modified: `backend/routers.py`, `backend/schemas.py`, `database/migrate.py`, `database/models.py`, `frontend/app.py`, `frontend/ui.py`,
`frontend/views/{backups,conflicts,dashboard,roster,settings}.py`, `scheduler/{context,roster_generator,roster_ops,validation}.py`,
`services/{auth,common,crud,reports}.py`, `.env.example`, `README.md`, tests `test_api_reports.py`, `test_leave_availability.py`.
New: `scheduler/reconcile.py`, `services/self_service.py`, `frontend/views/me.py`, `tools/diagnose.py`, `tests/test_auth_roles.py`,
`tests/test_reconcile_gaps.py`, table `leave_audit`.

## 3. Database safety
The migration is additive and idempotent: it adds the `leave_audit` table and provisions the two admin accounts. Before changing anything it copies the
database to `backups/` (`roster_as_uploaded_before_auth_fix.db` is your database exactly as uploaded; `roster_pre_rosteriq_original.db` is the very first original).
All 13 original tables are row-for-row identical and the 719 roster entries were not changed (verified by test and by direct comparison). No seed script was run.

## 4. Remaining coverage gaps (January 2027: 141) and their real reasons
| Reason | Gap-days |
|---|---|
| The only assigned employee is on a weekly off | 124 |
| The only assigned employee is on approved leave | 14 |
| The only assigned employee is on an approved comp-off | 3 |

By brand: GlowNest 21, PawCare 18, FitFuel 15, FreshBite 15, UrbanThread 15, DailyDose 12, HomeAura 12, PureHarvest 12, LuxeLoop 11, TechTrove 10.
Every one has no Active backup (none exist). 16 employees have no primary process and are the natural backup pool.

## 5. Limitations
* **Employee login by name alone is weak by design** (as requested): anyone who knows an employee's name can open that employee's own schedule and submit leave for them.
  It cannot reach anything else. Use the email prompt (shown when names clash) or add a PIN if this matters in production.
* No login rate-limiting / lockout.
* The two admin passwords are fixed by hash in `services/auth.py`; changing them means regenerating the hash there (no in-app password change by design).
* Any account in an existing database other than `sani`/`yatin` is deactivated (not deleted) at start-up, e.g. an admin you created earlier on the old first-run screen.
* The exact 12 / 166 figures could not be reproduced (see section 1).
* Deployment not performed; SQLite only.
