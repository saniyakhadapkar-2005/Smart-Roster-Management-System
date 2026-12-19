from datetime import date

import pytest

from scheduler.context import RosterContext
from services import crud
from services.common import Conflict, ServiceError
from tests.helpers import date_with_weekday


def test_leave_lifecycle(db):
    r = crud.create_leave(db, 5, date(2027, 3, 1), date(2027, 3, 3))
    assert r["status"] == "Pending"
    with pytest.raises(ServiceError):
        crud.create_leave(db, 5, date(2027, 3, 9), date(2027, 3, 5))
    with pytest.raises(Conflict):
        crud.create_leave(db, 5, date(2027, 3, 2), date(2027, 3, 4))   # overlaps
    # pending leave does not block scheduling; approved leave does
    ctx = RosterContext(db, date(2027, 3, 2), date(2027, 3, 2))
    assert not [c for c, _ in ctx.personal_blockers(5, date(2027, 3, 2)) if c == "APPROVED_LEAVE"]
    crud.set_leave_status(db, r["id"], "Approved")
    ctx = RosterContext(db, date(2027, 3, 2), date(2027, 3, 2))
    assert [c for c, _ in ctx.personal_blockers(5, date(2027, 3, 2)) if c == "APPROVED_LEAVE"]
    crud.set_leave_status(db, r["id"], "Rejected")
    ctx = RosterContext(db, date(2027, 3, 2), date(2027, 3, 2))
    assert not [c for c, _ in ctx.personal_blockers(5, date(2027, 3, 2)) if c == "APPROVED_LEAVE"]
    with pytest.raises(ServiceError):
        crud.set_leave_status(db, r["id"], "Maybe")


def test_leave_approval_warns_when_already_rostered(db):
    r = crud.create_leave(db, 2, date(2027, 1, 12), date(2027, 1, 13))      # Jan roster exists
    out = crud.set_leave_status(db, r["id"], "Approved")
    # the approval is no longer allowed to leave the roster inconsistent: affected Draft entries are reconciled and audited
    assert out["roster_entries_affected"] > 0 and "adjusted automatically" in out["message"]
    from scheduler.validation import detect_conflicts
    assert detect_conflicts(db, 2027, 1) == []


def test_weekly_availability_changes_eligibility(db):
    assert crud.get_availability(db, 3)["Thursday"] is True
    crud.set_weekly_offs(db, 3, ["Wednesday", "Thursday"])
    assert crud.get_availability(db, 3)["Thursday"] is False
    d = date_with_weekday(2027, 4, "Thursday")
    ctx = RosterContext(db, d, d)
    assert [c for c, _ in ctx.personal_blockers(3, d) if c == "WEEKLY_OFF"]
    with pytest.raises(ServiceError):
        crud.set_weekly_offs(db, 3, ["Funday"])
    assert len(crud.availability_matrix(db)) == 30


def test_public_holidays_and_comp_offs(db):
    h = crud.create_holiday(db, "Test Day", date(2027, 5, 5))
    with pytest.raises(Conflict):
        crud.create_holiday(db, "Test Day 2", date(2027, 5, 5))
    with pytest.raises(ServiceError):
        crud.create_holiday(db, "Brand day", date(2027, 5, 6), applies_to_all=False)
    crud.delete_holiday(db, h["id"])
    c = crud.create_comp_off(db, 4, date(2027, 5, 1), date(2027, 5, 10), "worked weekend")
    with pytest.raises(ServiceError):
        crud.create_comp_off(db, 4, date(2027, 5, 20), date(2027, 5, 10), "bad dates")
    with pytest.raises(Conflict):
        crud.create_comp_off(db, 4, date(2027, 5, 1), date(2027, 5, 10), "dup")
    crud.set_comp_off_status(db, c["id"], "Approved")
    ctx = RosterContext(db, date(2027, 5, 10), date(2027, 5, 10))
    assert [x for x, _ in ctx.personal_blockers(4, date(2027, 5, 10)) if x == "APPROVED_COMP_OFF"]
