import pytest

from database.models import Employee, RosterEntry
from scheduler.roster_generator import generate_monthly_roster
from services import crud
from services.common import Conflict, NotFound, ServiceError


def test_employee_crud(db):
    e = crud.create_employee(db, "Test Person", "test.person@example.com", pod_id=1, weekly_offs=["Sunday"])
    assert e["name"] == "Test Person" and e["weekly_offs"] == ["Sunday"]
    with pytest.raises(Conflict):
        crud.create_employee(db, "Dup", "TEST.person@example.com")
    with pytest.raises(ServiceError):
        crud.create_employee(db, "Bad", "not-an-email")
    with pytest.raises(ServiceError):
        crud.create_employee(db, "   ", "ok@example.com")
    e2 = crud.update_employee(db, e["id"], name="Renamed", pod_id=2)
    assert e2["name"] == "Renamed" and e2["pod_id"] == 2
    assert crud.list_employees(db, q="renamed")[0]["id"] == e["id"]
    res = crud.delete_employee(db, e["id"])
    assert res["deleted"] is True
    with pytest.raises(NotFound):
        crud.get_employee(db, e["id"])


def test_employee_with_history_is_deactivated_not_deleted(db):
    res = crud.delete_employee(db, 1)
    assert res["deleted"] is False
    assert db.get(Employee, 1).is_active is False
    assert db.query(RosterEntry).filter_by(employee_id=1).count() > 0   # history kept


def test_brand_and_process_crud(db):
    b = crud.create_brand(db, "Test Brand")
    with pytest.raises(Conflict):
        crud.create_brand(db, "test brand")
    p = crud.create_process(db, b["id"], "Returns", working_days=["Monday", "Tuesday", "Wednesday"], minimum_staff=2)
    assert p["working_days"] == ["Monday", "Tuesday", "Wednesday"]
    assert set(p["minimum_staff"].values()) == {2}
    r = crud.set_process_rules(db, p["id"], ["Monday", "Friday"], {"Monday": 3, "Friday": 1}, works_public_holiday=True)
    assert r["working_days"] == ["Monday", "Friday"] and r["works_public_holiday"] is True
    with pytest.raises(ServiceError):
        crud.set_process_rules(db, p["id"], [], 1)
    with pytest.raises(ServiceError):
        crud.set_process_rules(db, p["id"], ["Funday"], 1)
    assert crud.delete_process(db, p["id"])["deleted"] is True
    assert crud.delete_brand(db, b["id"])["deleted"] is True


def test_brand_with_history_is_closed_not_deleted(db):
    res = crud.delete_brand(db, 1)
    assert res["deleted"] is False
    assert [b for b in crud.list_brands(db) if b["id"] == 1][0]["is_active"] is False


def test_pod_crud(db):
    p = crud.create_pod(db, "Pod Z", "Zed Lead")
    with pytest.raises(Conflict):
        crud.create_pod(db, "pod z", "x")
    crud.update_pod(db, p["id"], lead_name="New Lead")
    assert [x for x in crud.list_pods(db) if x["id"] == p["id"]][0]["lead_name"] == "New Lead"
    crud.delete_pod(db, p["id"])
    with pytest.raises(Conflict):          # pod with employees cannot be deleted
        crud.delete_pod(db, 1)


def test_new_records_work_without_code_changes(db):
    """A brand-new brand/process/employee flows through scheduling with no hardcoding."""
    b = crud.create_brand(db, "Brand New")
    p = crud.create_process(db, b["id"], "Support", crud.WEEKDAYS if hasattr(crud, "WEEKDAYS") else None, 1)
    e = crud.create_employee(db, "Newbie", "newbie@example.com", pod_id=1, process_ids=[p["id"]], weekly_offs=["Sunday"])
    res = generate_monthly_roster(db, 2027, 3)
    assert res["success"]
    mine = db.query(RosterEntry).filter_by(employee_id=e["id"], process_id=p["id"]).count()
    assert mine > 20          # ~26 non-Sunday days, minus holidays, in March 2027
