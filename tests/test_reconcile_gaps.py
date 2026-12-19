import os
import sqlite3
import subprocess
import sys
from datetime import date

from conftest import ORIGINAL, ROOT, TMP
from database.models import AppSetting, RosterAudit, RosterEntry, User
from scheduler import roster_ops as ops
from scheduler.reconcile import reconcile_month
from scheduler.roster_generator import generate_monthly_roster
from scheduler.validation import backup_recommendations, coverage_report, coverage_summary, detect_conflicts
from services import crud, reports
from tests.helpers import free_employees, usable_for


def _gaps(db, y=2027, m=1):
    return [r for r in coverage_report(db, y, m) if r["status"] == "Gap"]


# ---------- conflicts: root cause + the real fix ----------
def test_stale_roster_creates_conflicts_with_root_cause_then_reconcile_fixes_them(db):
    assert detect_conflicts(db, 2027, 1) == []
    before_entries, before_gaps = db.query(RosterEntry).count(), len(_gaps(db))
    for e in crud.list_employees(db)[:4]:                       # master data changes AFTER the roster exists
        crud.set_weekly_offs(db, e["id"], e["weekly_offs"] + ["Sunday"])
    conflicts = detect_conflicts(db, 2027, 1)
    assert len(conflicts) == 38 and {c["type"] for c in conflicts} == {"Weekly-off conflict"}
    c = conflicts[0]                                             # every conflict is fully described
    for k in ("employee", "employee_id", "brand", "process", "date", "reason", "root_cause"):
        assert c[k] not in (None, "")
    assert "Sunday" in c["reason"] and "weekly-off" in c["root_cause"].lower()

    res = reconcile_month(db, 2027, 1, "tester")
    assert res["success"] and res["remaining_conflicts"] == 0
    assert detect_conflicts(db, 2027, 1) == []
    assert res["replaced"] + res["removed"] == 38
    # nothing hidden and nothing valid destroyed: removed entries show up as gaps, other entries untouched
    assert db.query(RosterEntry).count() == before_entries - res["removed"]
    assert len(_gaps(db)) == before_gaps + res["removed"]
    assert db.query(RosterAudit).filter_by(action="RECONCILE").count() >= 38
    assert not db.query(RosterEntry).filter(RosterEntry.employee_id.in_([1, 2, 3, 4]), RosterEntry.roster_date.in_(
        [date(2027, 1, d) for d in (3, 10, 17, 24, 31)])).count()


def test_holiday_and_rest_changes_are_reconciled(db):
    crud.create_holiday(db, "Surprise Holiday", date(2027, 1, 13))
    c = detect_conflicts(db, 2027, 1)
    assert len(c) == 17 and "Surprise Holiday" in c[0]["root_cause"]
    reconcile_month(db, 2027, 1, "tester")
    assert detect_conflicts(db, 2027, 1) == []
    crud.update_settings(db, {"max_consecutive_days": 5})       # tighter rest rule
    assert len(detect_conflicts(db, 2027, 1)) > 100
    res = reconcile_month(db, 2027, 1, "tester")
    assert res["remaining_conflicts"] == 0 and detect_conflicts(db, 2027, 1) == []
    from collections import defaultdict
    from datetime import timedelta
    days = defaultdict(set)
    for e in db.query(RosterEntry).all():
        days[e.employee_id].add(e.roster_date)
    longest = 0
    for ds in days.values():
        run, prev = 0, None
        for d in sorted(ds):
            run = run + 1 if prev and d - prev == timedelta(days=1) else 1
            longest, prev = max(longest, run), d
    assert longest <= 5


def test_deactivated_employee_and_closed_process_conflicts_reconcile(db):
    crud.update_employee(db, 1, is_active=False)
    assert {c["type"] for c in detect_conflicts(db, 2027, 1)} == {"Inactive employee"}
    reconcile_month(db, 2027, 1, "tester")
    assert detect_conflicts(db, 2027, 1) == []
    assert db.query(RosterEntry).filter_by(employee_id=1).count() == 0


def test_reconcile_prefers_eligible_active_backup(db):
    crud.set_weekly_offs(db, 1, crud.get_employee(db, 1)["weekly_offs"] + ["Sunday"])
    sunday, cand, pid = next((d, e, p) for d in (date(2027, 1, n) for n in (3, 10, 17, 24, 31))
                             for p in crud.get_employee(db, 1)["primary_process_ids"] for e in free_employees(db)
                             if db.query(RosterEntry).filter_by(employee_id=1, process_id=p, roster_date=d).count()
                             and usable_for(db, e, p, d))
    crud.create_backup(db, cand, pid, "Active")
    res = reconcile_month(db, 2027, 1, "tester")
    assert res["replaced"] >= 1
    e = db.query(RosterEntry).filter_by(employee_id=cand, process_id=pid, roster_date=sunday).one()
    assert e.source == "Backup" and detect_conflicts(db, 2027, 1) == []


def test_published_roster_is_not_reconciled(db):
    generate_monthly_roster(db, 2027, 2)
    ops.publish_roster(db, 2027, 2, "tester")
    crud.set_weekly_offs(db, 1, crud.get_employee(db, 1)["weekly_offs"] + ["Wednesday"])
    n = db.query(RosterEntry).count()
    res = reconcile_month(db, 2027, 2, "tester")
    assert not res["success"] and "Published" in res["message"] and db.query(RosterEntry).count() == n
    assert detect_conflicts(db, 2027, 2)          # still reported, never silently hidden


# ---------- gaps ----------
def test_every_existing_gap_is_explained_and_none_is_avoidable(db):
    gaps = _gaps(db)
    assert len(gaps) == 141
    for g in gaps:
        assert g["required"] == 1 and g["assigned"] == 0
        for k in ("eligible_employees", "available_employees", "unavailable", "trained_backup_exists", "backup_summary",
                  "reason_category", "root_cause"):
            assert k in g
        assert g["available_employees"] == [] and g["backup_options"] == []     # no genuinely eligible person was left unused
        assert g["trained_backup_exists"] is False
        assert "No backup resource is defined" in g["backup_summary"]
    assert len({g["reason_category"] for g in gaps}) >= 1
    s = coverage_summary(coverage_report(db, 2027, 1))
    assert s == {"process_days": 860, "gaps": 141, "coverage_pct": 83.6}


def test_gap_report_and_no_fabricated_backups(db):
    df = reports.gaps_df(db, 2027, 1)
    assert len(df) == 141 and {"Required staff", "Eligible employees", "Available employees", "Unavailable (reasons)",
                               "Trained backup exists", "Why not covered"} <= set(df.columns)
    assert crud.list_backups(db) == []                            # nothing was invented
    generate_monthly_roster(db, 2027, 1)
    assert crud.list_backups(db) == [] and len(_gaps(db)) == 141  # generation does not fabricate coverage


def test_recommendations_are_suggestions_and_backups_close_gaps_only_when_active(db):
    recs = backup_recommendations(db, 2027, 1)
    assert recs and crud.list_backups(db) == []                   # computing recommendations creates nothing
    r = recs[0]
    crud.create_backup(db, r["employee_id"], r["process_id"], "Pending Training")
    generate_monthly_roster(db, 2027, 1)
    assert len(_gaps(db)) == 141                                  # untrained backup: no effect
    bid = crud.list_backups(db)[0]["id"]
    crud.set_backup_status(db, bid, "Active")
    res = generate_monthly_roster(db, 2027, 1)
    assert res["generated"] == r["gap_days_coverable"] and len(_gaps(db)) == 141 - r["gap_days_coverable"]
    assert detect_conflicts(db, 2027, 1) == []
    assert all(e.source == "Backup" for e in db.query(RosterEntry).filter_by(employee_id=r["employee_id"], process_id=r["process_id"]))


# ---------- dashboard ----------
def test_dashboard_metrics_match_database(db):
    generate_monthly_roster(db, 2027, 2)
    crud.update_employee(db, 30, is_active=False)
    free = free_employees(db)[:2]
    crud.create_backup(db, free[0], 1, "Active", emergency_reserve=True)
    crud.create_backup(db, free[1], 2, "Pending Training")
    con = sqlite3.connect(os.environ["DATABASE_URL"].replace("sqlite:///", ""))
    q = lambda sql: con.execute(sql).fetchone()[0]                # noqa: E731
    for (y, m) in ((2027, 1), (2027, 2)):
        t = reports.dashboard_stats(db, y, m)["totals"]
        assert t["employees"] == q("select count(*) from employees")
        assert t["active_employees"] == q("select count(*) from employees where is_active=1") == 29
        assert t["brands"] == q("select count(*) from brands") and t["processes"] == q("select count(*) from processes")
        assert t["pods"] == q("select count(*) from pods")
        first, last = f"{y}-{m:02d}-01", f"{y}-{m:02d}-31"
        assert t["roster_assignments_month"] == q(f"select count(*) from roster_entries where roster_date between '{first}' and '{last}'")
        assert t["roster_assignments_all"] == q("select count(*) from roster_entries")
        summ = coverage_summary(coverage_report(db, y, m))
        assert t["coverage_pct"] == summ["coverage_pct"] and t["coverage_gaps"] == summ["gaps"]
        assert t["conflicts"] == len(detect_conflicts(db, y, m))
        assert t["backup_employees"] == 2 and t["active_backups"] == 1 and t["emergency_reserves"] == 1
    jan = reports.dashboard_stats(db, 2027, 1)
    feb = reports.dashboard_stats(db, 2027, 2)
    assert jan["totals"]["roster_assignments_month"] == 719 and feb["totals"]["roster_assignments_month"] != 719
    assert jan["period"]["status"] == feb["period"]["status"] == "Draft"
    ops.publish_roster(db, 2027, 2, "tester")
    assert reports.dashboard_stats(db, 2027, 2)["period"]["status"] == "Published"
    assert reports.dashboard_stats(db, 2027, 1)["period"]["status"] == "Draft"


# ---------- migration / preservation on a fresh copy of the ORIGINAL database ----------
def test_migration_on_original_database_preserves_everything_and_is_idempotent():
    work = TMP / "migration_check"
    work.mkdir(exist_ok=True)
    target = work / "roster.db"
    target.write_bytes(ORIGINAL.read_bytes())
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{target.as_posix()}", "PYTHONPATH": str(ROOT)}
    for _ in range(2):
        out = subprocess.run([sys.executable, "-m", "database.migrate"], cwd=ROOT, env=env, capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
    backups = list((work / "backups").glob("*.db"))
    assert len(backups) == 1                                    # backup taken once, before the first modification
    assert backups[0].read_bytes() == ORIGINAL.read_bytes()      # ...and it is an exact copy of the original
    a, b = sqlite3.connect(f"file:{ORIGINAL}?mode=ro", uri=True), sqlite3.connect(target)
    for (t,) in a.execute("select name from sqlite_master where type='table'").fetchall():
        cols = ",".join(r[1] for r in a.execute(f"pragma table_info({t})"))
        q = f"select {cols} from {t} order by 1"
        assert a.execute(q).fetchall() == b.execute(q).fetchall(), t
    assert b.execute("select count(*) from roster_entries").fetchone()[0] == 719
    assert sorted(r[0] for r in b.execute("select username from users")) == ["sani", "yatin"]
    assert b.execute("select count(*) from leave_audit").fetchone()[0] == 0
