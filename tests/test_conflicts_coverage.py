from datetime import date

from database.models import Process, RosterEntry
from scheduler.roster_generator import generate_monthly_roster
from scheduler.validation import coverage_report, coverage_summary, detect_conflicts, validate_assignment
from services import crud
from tests.helpers import date_with_weekday, free_employees, usable_for


def _add(db, emp, proc_id, d, brand_id=None):
    proc = db.get(Process, proc_id)
    db.add(RosterEntry(employee_id=emp, brand_id=brand_id or proc.brand_id, process_id=proc_id, roster_date=d,
                       status="Assigned", source="Manual"))
    db.commit()


def _types(db, y, m):
    return {c["type"] for c in detect_conflicts(db, y, m)}


def _emp1(db):
    e = crud.get_employee(db, 1)
    return e, e["primary_process_ids"][0]


def test_existing_roster_has_no_conflicts_and_known_gaps(db):
    assert detect_conflicts(db, 2027, 1) == []
    s = coverage_summary(coverage_report(db, 2027, 1))
    assert s == {"process_days": 860, "gaps": 141, "coverage_pct": 83.6}


def test_weekly_off_conflict_has_full_detail(db):
    e, pid = _emp1(db)
    d = date_with_weekday(2027, 3, e["weekly_offs"][0])
    _add(db, 1, pid, d)
    c = [x for x in detect_conflicts(db, 2027, 3) if x["code"] == "WEEKLY_OFF"][0]
    assert c["employee"] == "Employee 1" and c["brand"] and c["process"] and c["date"] == d and e["weekly_offs"][0] in c["reason"]


def test_leave_compoff_holiday_closed_process(db):
    e, pid = _emp1(db)
    free = date(2027, 3, 9)        # Tuesday; Employee 1's weekly off is Monday
    crud.set_leave_status(db, crud.create_leave(db, 1, free, free)["id"], "Approved")
    _add(db, 1, pid, free)
    assert "Approved leave" in _types(db, 2027, 3)
    d2 = date(2027, 3, 10)
    crud.set_comp_off_status(db, crud.create_comp_off(db, 1, date(2027, 3, 1), d2, "x")["id"], "Approved")
    _add(db, 1, pid, d2)
    assert "Approved comp-off" in _types(db, 2027, 3)
    d3 = date(2027, 3, 11)
    crud.create_holiday(db, "Test Holiday", d3)
    crud.set_process_rules(db, pid, ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"], 1, works_public_holiday=False)
    _add(db, 1, pid, d3)
    assert "Public holiday" in _types(db, 2027, 3)
    crud.update_process(db, pid, is_active=False)
    d4 = date(2027, 3, 12)
    _add(db, 1, pid, d4)
    closed = [c for c in detect_conflicts(db, 2027, 3) if c["code"] == "CLOSED_PROCESS" and c["date"] == d4]
    assert closed and "closed" in closed[0]["reason"].lower()


def test_mismatch_and_cross_brand_and_rest(db):
    e, pid = _emp1(db)
    other_proc = next(p for p in crud.list_processes(db) if p["brand_id"] != db.get(Process, pid).brand_id)
    d = date(2027, 3, 9)
    _add(db, 1, other_proc["id"], d)                       # employee 1 on someone else's process
    _add(db, 1, pid, d)                                    # ...and on own brand the same day
    t = _types(db, 2027, 3)
    assert "Employee/process mismatch" in t and "Cross-brand double booking" in t
    for i in range(1, 9):                                  # 8 consecutive days in April
        _add(db, 2, crud.get_employee(db, 2)["primary_process_ids"][0], date(2027, 4, i))
    assert "Rest-rule violation" in _types(db, 2027, 4)


def test_coverage_gap_explained_with_backup_suggestions(db):
    generate_monthly_roster(db, 2027, 2)
    e = db.query(RosterEntry).filter(RosterEntry.roster_date >= "2027-02-01").first()
    pid, d = e.process_id, e.roster_date
    ok = [x for x in free_employees(db) if usable_for(db, x, pid, d)]
    assert len(ok) >= 2
    crud.create_backup(db, ok[0], pid, "Active")
    crud.create_backup(db, ok[1], pid, "Pending Training")
    db.delete(e)
    db.commit()
    gap = [r for r in coverage_report(db, 2027, 2) if r["process_id"] == pid and r["date"] == d][0]
    assert gap["status"] == "Gap" and gap["required"] == 1 and gap["assigned"] == 0
    assert gap["explanation"]
    assert [o["employee_id"] for o in gap["backup_options"]] == [ok[0]]
    assert any("Pending Training" in u["reason"] for u in gap["unusable_backups"])


def test_validate_assignment_dry_run(db):
    e, pid = _emp1(db)
    d = date_with_weekday(2027, 3, e["weekly_offs"][0])
    v = validate_assignment(db, 1, pid, d)
    assert not v["valid"] and v["issues"][0]["type"]
    ok = validate_assignment(db, 1, pid, date(2027, 3, 9))
    assert ok["valid"] and ok["role"] == "Primary"
