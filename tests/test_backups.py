from datetime import date

import pytest

from database.models import RosterEntry
from scheduler.context import RosterContext
from scheduler.roster_generator import generate_monthly_roster
from scheduler.validation import coverage_report
from services import crud
from services.common import Conflict, ServiceError
from tests.helpers import gap_with_available_backup, usable_for


def _free_employee(db):
    return next(e for e in crud.list_employees(db) if not e["primary"])


def _gap_process(db, y=2027, m=2):
    generate_monthly_roster(db, y, m)
    gap = next(r for r in coverage_report(db, y, m) if r["status"] == "Gap")
    return gap


def test_backup_validation_and_duplicates(db):
    e = _free_employee(db)
    b = crud.create_backup(db, e["id"], 1)
    assert crud.list_backups(db)[0]["status"] == "Pending Training"      # never auto-activated
    with pytest.raises(Conflict):
        crud.create_backup(db, e["id"], 1)                                # duplicate
    primary = crud.get_employee(db, 1)["primary_process_ids"][0]
    with pytest.raises(Conflict):
        crud.create_backup(db, 1, primary)                               # primary stays separate
    with pytest.raises(ServiceError):
        crud.create_backup(db, e["id"], 2, status="Bogus")
    crud.set_backup_status(db, b["id"], "Active")
    crud.set_backup_reserve(db, b["id"], True)
    row = crud.list_backups(db)[0]
    assert row["status"] == "Active" and row["emergency_reserve"] is True
    assert crud.list_backups(db, reserves_only=True)
    crud.delete_backup(db, b["id"])
    assert crud.list_backups(db) == []


def test_only_active_backups_are_scheduled(db):
    generate_monthly_roster(db, 2027, 2)
    gap, emp_id = gap_with_available_backup(db, 2027, 2)
    pid, d = gap["process_id"], gap["date"]
    e = {"id": emp_id}
    b = crud.create_backup(db, e["id"], pid)                # Pending Training
    before = db.query(RosterEntry).count()
    generate_monthly_roster(db, 2027, 2)
    assert db.query(RosterEntry).count() == before, "pending-training backup must not be used"
    crud.set_backup_status(db, b["id"], "Inactive")
    generate_monthly_roster(db, 2027, 2)
    assert db.query(RosterEntry).count() == before, "inactive backup must not be used"
    crud.set_backup_status(db, b["id"], "Active")
    res = generate_monthly_roster(db, 2027, 2)
    assert res["generated"] > 0
    used = db.query(RosterEntry).filter_by(employee_id=e["id"], process_id=pid, roster_date=d).first()
    assert used is not None and used.source == "Backup"


def test_backup_availability_is_checked(db):
    generate_monthly_roster(db, 2027, 2)
    gap, emp_id = gap_with_available_backup(db, 2027, 2)
    pid, d = gap["process_id"], gap["date"]
    e = {"id": emp_id}
    b = crud.create_backup(db, e["id"], pid, "Active")
    lv = crud.create_leave(db, e["id"], d, d)
    crud.set_leave_status(db, lv["id"], "Approved")                    # backup on approved leave
    generate_monthly_roster(db, 2027, 2)
    assert db.query(RosterEntry).filter_by(employee_id=e["id"], roster_date=d).count() == 0
    ctx = RosterContext(db, d, d)
    assert [c for c, _ in ctx.check_assignment(e["id"], pid, d)[1] if c == "APPROVED_LEAVE"]


def test_emergency_reserve_used_after_regular_backup(db):
    generate_monthly_roster(db, 2027, 2)
    gap, first = gap_with_available_backup(db, 2027, 2)
    pid = gap["process_id"]
    second = next(x["id"] for x in crud.list_employees(db) if not x["primary"] and x["id"] != first
                  and usable_for(db, x["id"], pid, gap["date"]))
    regular, reserve = {"id": first}, {"id": second}
    crud.create_backup(db, reserve["id"], pid, "Active", emergency_reserve=True)
    crud.create_backup(db, regular["id"], pid, "Active", emergency_reserve=False)
    generate_monthly_roster(db, 2027, 2)
    reg_days = db.query(RosterEntry).filter_by(employee_id=regular["id"], process_id=pid).count()
    res_days = db.query(RosterEntry).filter_by(employee_id=reserve["id"], process_id=pid).count()
    assert reg_days > 0 and reg_days >= res_days
