from collections import defaultdict
from datetime import timedelta

from database.models import RosterAudit, RosterEntry, RosterPeriod
from scheduler import roster_ops as ops
from scheduler.roster_generator import generate_monthly_roster
from scheduler.validation import coverage_report, detect_conflicts
from services import crud
from services.common import Conflict, NotFound, ServiceError
import pytest


def test_generation_creates_valid_draft_without_duplicates(db):
    res = generate_monthly_roster(db, 2027, 2)
    assert res["success"] and res["generated"] > 500 and res["period_status"] == "Draft"
    n = db.query(RosterEntry).count()
    again = generate_monthly_roster(db, 2027, 2)
    assert again["success"] and again["generated"] == 0 and db.query(RosterEntry).count() == n
    assert detect_conflicts(db, 2027, 2) == []
    seen = set()
    for e in db.query(RosterEntry).all():
        k = (e.employee_id, e.process_id, e.roster_date)
        assert k not in seen
        seen.add(k)


def test_existing_january_roster_is_never_overwritten(db):
    before = sorted((e.id, e.employee_id, e.process_id, str(e.roster_date)) for e in db.query(RosterEntry).filter(RosterEntry.roster_date <= "2027-01-31"))
    res = generate_monthly_roster(db, 2027, 1)             # fill mode
    assert res["success"] and res["generated"] == 0
    after = sorted((e.id, e.employee_id, e.process_id, str(e.roster_date)) for e in db.query(RosterEntry).filter(RosterEntry.roster_date <= "2027-01-31"))
    assert before == after and len(after) == 719


def test_regenerate_requires_confirmation_and_keeps_manual_edits(db):
    generate_monthly_roster(db, 2027, 2)
    refused = generate_monthly_roster(db, 2027, 2, mode="regenerate")
    assert not refused["success"] and "confirm" in refused["message"].lower()
    entry = _swappable_entry(db)
    ops.edit_assignment(db, entry.id, entry._alt, "tester")
    manual_id = entry.id
    n_auto = db.query(RosterEntry).filter(RosterEntry.source != "Manual", RosterEntry.roster_date >= "2027-02-01").count()
    res = generate_monthly_roster(db, 2027, 2, mode="regenerate", confirm_regenerate=True, user="tester")
    assert res["success"] and res["removed"] == n_auto
    assert db.get(RosterEntry, manual_id).source == "Manual"
    assert detect_conflicts(db, 2027, 2) == []


def test_published_roster_is_never_overwritten(db):
    generate_monthly_roster(db, 2027, 2)
    ops.publish_roster(db, 2027, 2, "tester")
    n = db.query(RosterEntry).count()
    for mode, confirm in (("fill", False), ("regenerate", True)):
        res = generate_monthly_roster(db, 2027, 2, mode=mode, confirm_regenerate=confirm)
        assert not res["success"] and "Published" in res["message"]
    assert db.query(RosterEntry).count() == n
    entry = db.query(RosterEntry).filter(RosterEntry.roster_date >= "2027-02-01").first()
    with pytest.raises(Conflict):
        ops.remove_assignment(db, entry.id, "tester")
    ops.unpublish_roster(db, 2027, 2, "tester")
    assert db.query(RosterPeriod).filter_by(year=2027, month=2).one().status == "Draft"


def test_publish_blocked_by_conflicts_and_empty_months(db):
    with pytest.raises(ServiceError):
        ops.publish_roster(db, 2030, 1, "tester")
    generate_monthly_roster(db, 2027, 2)
    e = db.query(RosterEntry).filter(RosterEntry.roster_date >= "2027-02-01").first()
    off = crud.get_employee(db, e.employee_id)["weekly_offs"]
    crud.set_weekly_offs(db, e.employee_id, sorted(set(off) | {e.roster_date.strftime("%A")}))   # creates a conflict
    with pytest.raises(Conflict) as exc:
        ops.publish_roster(db, 2027, 2, "tester")
    assert exc.value.details and "Weekly" in exc.value.details[0]["type"]


def test_rest_rule_never_violated_by_generator(db):
    generate_monthly_roster(db, 2027, 2)
    limit = int(crud.get_settings(db)["max_consecutive_days"])
    days = defaultdict(set)
    for e in db.query(RosterEntry).all():
        days[e.employee_id].add(e.roster_date)
    longest = 0
    for ds in days.values():
        run, prev = 0, None
        for d in sorted(ds):
            run = run + 1 if prev and d - prev == timedelta(days=1) else 1
            longest, prev = max(longest, run), d
    assert longest <= limit


def test_roster_filters_and_audit(db):
    generate_monthly_roster(db, 2027, 2)
    all_rows = ops.get_roster(db, 2027, 2)
    assert ops.get_roster(db, 2027, 2, employee_id=1) and all(r["employee_id"] == 1 for r in ops.get_roster(db, 2027, 2, employee_id=1))
    assert all(r["brand_id"] == 1 for r in ops.get_roster(db, 2027, 2, brand_id=1))
    assert all(r["pod_id"] == 2 for r in ops.get_roster(db, 2027, 2, pod_id=2))
    one = ops.get_roster(db, 2027, 2, date_from=all_rows[0]["date"], date_to=all_rows[0]["date"])
    assert one and all(r["date"] == all_rows[0]["date"] for r in one)
    assert db.query(RosterAudit).filter(RosterAudit.action == "GENERATE").count() == 1
    assert ops.audit_log(db, 2027, 2)


# -------- manual editing --------
def _swappable_entry(db):
    """Entry plus an eligible replacement. Primary staff have no spare capacity in this data set, so an
    Active, trained backup who is genuinely available is registered first."""
    from tests.helpers import free_employees, usable_for
    for e in db.query(RosterEntry).filter(RosterEntry.roster_date >= "2027-02-01").order_by(RosterEntry.id):
        for emp in free_employees(db):
            if usable_for(db, emp, e.process_id, e.roster_date):
                crud.create_backup(db, emp, e.process_id, "Active")
                e._alt = emp
                return e
    raise AssertionError("no swappable entry found")


def test_manual_edit_valid_saves_and_audits(db):
    generate_monthly_roster(db, 2027, 2)
    e = _swappable_entry(db)
    old, new, eid = e.employee_id, e._alt, e.id
    out = ops.edit_assignment(db, eid, new, "alice", "cover swap")
    db.expire_all()
    row = db.get(RosterEntry, eid)
    assert row.employee_id == new and row.source == "Manual"
    a = db.query(RosterAudit).filter_by(action="EDIT", entry_id=eid).one()
    assert a.old_employee_id == old and a.employee_id == new and a.performed_by == "alice"


def test_manual_edit_invalid_is_rejected_with_clear_reasons(db):
    generate_monthly_roster(db, 2027, 2)
    e = db.query(RosterEntry).filter(RosterEntry.roster_date >= "2027-02-01").first()
    eid, orig, d = e.id, e.employee_id, e.roster_date
    outsider = next(x["id"] for x in crud.list_employees(db) if x["id"] != orig and e.process_id not in x["primary_process_ids"])
    with pytest.raises(Conflict) as exc:
        ops.edit_assignment(db, eid, outsider, "alice")
    types = {d_["type"] for d_ in exc.value.details}
    assert "Employee/process mismatch" in types
    db.expire_all()
    assert db.get(RosterEntry, eid).employee_id == orig                          # unchanged
    assert db.query(RosterAudit).filter_by(action="EDIT").count() == 0
    with pytest.raises(ServiceError):
        ops.edit_assignment(db, eid, orig, "alice")                              # no-op rejected
    with pytest.raises(NotFound):
        ops.edit_assignment(db, 999999, outsider, "alice")


def test_manual_add_and_remove(db):
    generate_monthly_roster(db, 2027, 2)
    gap = next(r for r in coverage_report(db, 2027, 2) if r["status"] == "Gap")
    emp = crud.list_employees(db)[0]["id"]
    with pytest.raises(Conflict):                                                # not eligible for that gap's process
        ops.add_assignment(db, emp, gap["process_id"], gap["date"], "alice")
    e = db.query(RosterEntry).filter(RosterEntry.roster_date >= "2027-02-01").first()
    ops.remove_assignment(db, e.id, "alice")
    res = ops.add_assignment(db, e.employee_id, e.process_id, e.roster_date, "alice")   # put it back (valid)
    assert res["entry_id"] and db.query(RosterAudit).filter(RosterAudit.action.in_(["ADD", "REMOVE"])).count() == 2
