"""Login (Admin/Employee), role validation, and backend permission enforcement."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from backend import routers
from backend.main import app
from database.models import Employee, Leave, LeaveAudit, RosterEntry, User
from scheduler import roster_ops as ops
from scheduler.reconcile import reconcile_month
from scheduler.roster_generator import generate_monthly_roster
from services import auth, crud, reports, self_service as ss
from services.common import PermissionDenied, ServiceError, Unauthorized

FUT = date.today() + timedelta(days=60)


def emp_actor(eid, name="x"):
    return {"role": "employee", "username": name, "employee_id": eid}


ADMIN = {"role": "admin", "username": "sani", "employee_id": None}


# ---------------- 1-3 admin login ----------------
def test_admin_login_sani(db):
    a = auth.login(db, "Admin", "sani", "sani@123")
    assert a == {"role": "admin", "username": "sani", "employee_id": None}


def test_admin_login_yatin(db):
    assert auth.login(db, "Admin", "yatin", "yatin@123")["role"] == "admin"
    assert auth.login(db, "admin", " YATIN ", "yatin@123")["username"] == "yatin"   # case/space tolerant username


@pytest.mark.parametrize("user,pw", [("sani", "wrong"), ("sani", ""), ("sani", None), ("yatin", "sani@123"),
                                      ("sani", "yatin@123"), ("root", "sani@123"), ("", ""), ("admin", "admin")])
def test_invalid_admin_credentials(db, user, pw):
    with pytest.raises(Unauthorized):
        auth.login(db, "Admin", user, pw)


def test_role_dropdown_is_not_trusted(db):
    with pytest.raises(Unauthorized):
        auth.login(db, "Employee", "sani")                  # admin name on the Employee tab: no such employee
    with pytest.raises(Unauthorized):
        auth.login(db, "Admin", "Employee 5", "anything")   # employee name on the Admin tab
    with pytest.raises(Unauthorized):
        auth.login(db, "Manager", "sani", "sani@123")       # removed role
    emp = auth.login(db, "Employee", "Employee 5")
    assert emp["role"] == "employee" and emp["employee_id"] == 5     # never admin, whatever the typed name


def test_exactly_two_admins_hashed_and_idempotent(db):
    users = db.query(User).all()
    assert sorted(u.username for u in users) == ["sani", "yatin"]
    assert all(u.role == "admin" and u.password_hash.startswith("pbkdf2$") for u in users)
    assert all("sani@123" not in u.password_hash and "yatin@123" not in u.password_hash for u in users)
    for _ in range(3):
        auth.ensure_authorized_admins(db)
    assert db.query(User).count() == 2


def test_existing_account_with_same_username_is_reconciled_and_others_cannot_be_admin(db):
    sani = db.query(User).filter_by(username="sani").one()
    sani.role, sani.is_active, sani.password_hash = "viewer", False, auth.hash_password("old-password")
    db.add(User(username="boss", password_hash=auth.hash_password("bosspass1"), role="admin", is_active=True))
    db.commit()
    res = auth.ensure_authorized_admins(db)
    assert "sani" in res["updated"] and "boss" in res["deactivated"]
    assert auth.login(db, "Admin", "sani", "sani@123")["role"] == "admin"
    with pytest.raises(Unauthorized):
        auth.login(db, "Admin", "sani", "old-password")
    with pytest.raises(Unauthorized):
        auth.login(db, "Admin", "boss", "bosspass1")               # arbitrary admin rows are not authorised
    assert db.query(User).filter(User.username.ilike("sani")).count() == 1


# ---------------- 4-6 employee login ----------------
def test_employee_login_valid_active_name(db):
    for typed in ("Employee 12", "  employee   12 ", "EMPLOYEE 12"):
        a = auth.login(db, "Employee", typed)
        assert a["employee_id"] == 12 and a["role"] == "employee"


def test_employee_login_invalid_name_and_no_fake_records(db):
    n = db.query(Employee).count()
    for bad in ("Nobody Here", "", "   ", "Employee 1000", "Employee"):
        with pytest.raises(Unauthorized):
            auth.login(db, "Employee", bad)
    assert db.query(Employee).count() == n


def test_inactive_employee_cannot_login(db):
    crud.update_employee(db, 12, is_active=False)
    with pytest.raises(Unauthorized) as exc:
        auth.login(db, "Employee", "Employee 12")
    assert "inactive" in exc.value.message.lower()


def test_duplicate_names_require_email(db):
    crud.create_employee(db, "Employee 7", "second.seven@example.com")
    with pytest.raises(Unauthorized) as exc:
        auth.login(db, "Employee", "Employee 7")
    assert exc.value.details == [{"needs_email": True}]
    a = auth.login(db, "Employee", "Employee 7", email="SECOND.seven@example.com")
    assert a["employee_id"] != 7
    with pytest.raises(Unauthorized):
        auth.login(db, "Employee", "Employee 7", email="wrong@example.com")


# ---------------- 7-8 access control (service layer) ----------------
ADMIN_ONLY_CALLS = [
    lambda db: crud.list_employees(db),
    lambda db: crud.create_employee(db, "Sneaky", "sneaky@example.com"),
    lambda db: crud.update_employee(db, 1, name="Hacked"),
    lambda db: crud.delete_employee(db, 1),
    lambda db: crud.create_brand(db, "X"),
    lambda db: crud.create_pod(db, "P", "L"),
    lambda db: crud.create_process(db, 1, "Proc"),
    lambda db: crud.set_weekly_offs(db, 5, ["Monday"]),
    lambda db: crud.create_backup(db, 20, 1),
    lambda db: crud.update_settings(db, {"max_consecutive_days": 3}),
    lambda db: crud.get_settings(db),
    lambda db: crud.set_leave_status(db, 3, "Approved"),
    lambda db: crud.set_comp_off_status(db, 2, "Approved"),
    lambda db: generate_monthly_roster(db, 2027, 5),
    lambda db: ops.publish_roster(db, 2027, 1),
    lambda db: ops.unpublish_roster(db, 2027, 1),
    lambda db: ops.edit_assignment(db, 1, 2),
    lambda db: ops.remove_assignment(db, 1),
    lambda db: ops.get_roster(db, 2027, 1),
    lambda db: reports.dashboard_stats(db, 2027, 1),
    lambda db: reports.employee_report(db, 2027, 1),
    lambda db: reconcile_month(db, 2027, 1),
]


@pytest.mark.parametrize("i", range(len(ADMIN_ONLY_CALLS)))
def test_employee_cannot_use_admin_services(db, i):
    with auth.acting_as(emp_actor(5)):
        with pytest.raises(PermissionDenied):
            ADMIN_ONLY_CALLS[i](db)
    with auth.acting_as(auth.ANONYMOUS):
        with pytest.raises(PermissionDenied):
            ADMIN_ONLY_CALLS[i](db)


def test_admin_actor_passes_the_same_guards(db):
    with auth.acting_as(ADMIN):
        assert len(crud.list_employees(db)) == 30
        assert reports.dashboard_stats(db, 2027, 1)["totals"]["roster_assignments_month"] == 719


def test_employee_cannot_read_other_employees(db):
    with auth.acting_as(emp_actor(5)):
        assert crud.get_employee(db, 5)["id"] == 5
        with pytest.raises(PermissionDenied):
            crud.get_employee(db, 6)
        assert {l["employee_id"] for l in crud.list_leaves(db)} <= {5}
        assert {l["employee_id"] for l in crud.list_leaves(db, employee_id=4)} <= {5}   # filter cannot widen scope
        with pytest.raises(PermissionDenied):
            crud.create_leave(db, 6, FUT, FUT)                                       # for somebody else
        prof = ss.my_profile(db)
        assert prof["id"] == 5 and prof["name"] == "Employee 5"
        r = ss.my_roster(db, 2027, 1)
        working = [d for d in r["days"] if d["status"] == "Working"]
        mine = db.query(RosterEntry).filter(RosterEntry.employee_id == 5, RosterEntry.roster_date >= date(2027, 1, 1),
                                            RosterEntry.roster_date <= date(2027, 1, 31)).count()
        assert len({d["date"] for d in working}) > 0 and mine >= len(working)
    with auth.acting_as(ADMIN):
        with pytest.raises(PermissionDenied):                       # self-service is for employees only
            ss.my_profile(db)


# ---------------- 9-11 leave management ----------------
def test_employee_submits_own_leave_only_as_pending(db):
    with auth.acting_as(emp_actor(5)):
        r = ss.submit_my_leave(db, FUT, FUT + timedelta(days=1), "Planned Leave")
        assert r["status"] == "Pending"
        mine = ss.my_leaves(db)
        assert [l["status"] for l in mine if l["id"] == r["id"]] == ["Pending"]
        with pytest.raises(ServiceError):
            ss.submit_my_leave(db, FUT + timedelta(days=5), FUT, "Planned Leave")         # end before start
        with pytest.raises(ServiceError):
            ss.submit_my_leave(db, date.today() - timedelta(days=3), FUT, "Planned Leave")  # starts in the past
        with pytest.raises(ServiceError):
            ss.submit_my_leave(db, FUT, FUT + timedelta(days=120), "Planned Leave")       # too long
        with pytest.raises(ServiceError):
            ss.submit_my_leave(db, FUT, FUT, "Planned Leave")                              # duplicate / overlap
        assert not [n for n in ss.my_notifications(db) if "approved" in n["message"]]
    assert db.query(LeaveAudit).filter_by(leave_id=r["id"], action="SUBMITTED").count() == 1
    assert db.get(Leave, r["id"]).employee_id == 5


def test_employee_cannot_approve_or_reject_leave(db):
    with auth.acting_as(emp_actor(5)):
        lid = ss.submit_my_leave(db, FUT, FUT, "Planned Leave")["id"]
        for status in ("Approved", "Rejected"):
            with pytest.raises(PermissionDenied):
                crud.set_leave_status(db, lid, status)
    assert db.get(Leave, lid).status == "Pending"


def test_admin_approves_and_rejects_with_history(db):
    with auth.acting_as(emp_actor(5)):
        a = ss.submit_my_leave(db, FUT, FUT, "Planned Leave")["id"]
        b = ss.submit_my_leave(db, FUT + timedelta(days=10), FUT + timedelta(days=11), "Sick Leave")["id"]
    with auth.acting_as(ADMIN):
        assert crud.set_leave_status(db, a, "Approved")["status"] == "Approved"
        assert crud.set_leave_status(db, b, "Rejected")["status"] == "Rejected"
        with pytest.raises(ServiceError):
            crud.set_leave_status(db, a, "Maybe")
    acts = [x.action for x in db.query(LeaveAudit).filter(LeaveAudit.leave_id.in_([a, b])).order_by(LeaveAudit.leave_id, LeaveAudit.id)]
    assert acts == ["SUBMITTED", "APPROVED", "SUBMITTED", "REJECTED"]
    assert db.query(LeaveAudit).filter_by(leave_id=a, action="APPROVED").one().performed_by == "sani"
    with auth.acting_as(emp_actor(5)):
        msgs = " ".join(n["message"] for n in ss.my_notifications(db))
        assert "approved" in msgs and "rejected" in msgs


def test_admin_cannot_approve_own_employee_leave_if_acting_as_that_employee(db):
    lid = crud.create_leave(db, 5, FUT, FUT)["id"]
    with auth.acting_as({"role": "admin", "username": "x", "employee_id": 5}):
        with pytest.raises(PermissionDenied):
            crud.set_leave_status(db, lid, "Approved")


def test_approved_leave_respected_pending_not(db):
    """Roster generation honours approved leave; pending/rejected leave follow the existing rules (do not block)."""
    pid = crud.get_employee(db, 1)["primary_process_ids"][0]
    d = date(2027, 8, 10)                                           # a Tuesday; Employee 1's weekly off is Monday
    pend = crud.create_leave(db, 1, d, d)
    generate_monthly_roster(db, 2027, 8)
    assert db.query(RosterEntry).filter_by(employee_id=1, roster_date=d).count() > 0        # pending: still scheduled
    crud.set_leave_status(db, pend["id"], "Approved")               # approval reconciles the Draft roster
    assert db.query(RosterEntry).filter_by(employee_id=1, roster_date=d).count() == 0
    rej = crud.create_leave(db, 1, date(2027, 8, 12), date(2027, 8, 12))
    crud.set_leave_status(db, rej["id"], "Rejected")
    res = generate_monthly_roster(db, 2027, 8)
    assert db.query(RosterEntry).filter_by(employee_id=1, roster_date=date(2027, 8, 12)).count() > 0   # rejected: scheduled
    assert db.query(RosterEntry).filter_by(employee_id=1, roster_date=d).count() == 0               # approved: never


# ---------------- API-level enforcement ----------------
@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setattr(routers, "AUTH_ENABLED", True)
    with TestClient(app) as c:
        yield c


def _hdr(api, role, user, pw=None, email=None):
    r = api.post("/auth/login", json={"role": role, "username": user, "password": pw, "email": email})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_api_login_and_removed_registration(api):
    assert api.post("/auth/login", json={"role": "Admin", "username": "sani", "password": "bad"}).status_code == 401
    assert api.post("/auth/login", json={"role": "Employee", "username": "Nobody"}).status_code == 401
    assert api.post("/auth/login", json={"role": "Manager", "username": "sani", "password": "sani@123"}).status_code == 401
    assert api.post("/auth/bootstrap", json={"username": "evil", "password": "evilpass1"}).status_code in (404, 405)
    assert api.post("/auth/users", json={"username": "evil", "password": "evilpass1", "role": "admin"}).status_code in (404, 405)
    assert api.get("/employees").status_code == 401


def test_api_admin_has_full_access(api):
    for who, pw in (("sani", "sani@123"), ("yatin", "yatin@123")):
        h = _hdr(api, "Admin", who, pw)
        assert api.get("/employees", headers=h).status_code == 200
        assert api.get("/dashboard", params={"year": 2027, "month": 1}, headers=h).status_code == 200
        assert api.get("/settings", headers=h).status_code == 200


def test_api_employee_is_confined_to_own_data(api):
    h = _hdr(api, "Employee", "Employee 5")
    assert api.get("/me/profile", headers=h).json()["id"] == 5
    for path in ("/employees", "/employees/6", "/dashboard?year=2027&month=1", "/leaves", "/settings", "/brands", "/pods",
                 "/backups", "/roster?year=2027&month=1", "/roster/conflicts?year=2027&month=1", "/comp-offs",
                 "/reports/roster?year=2027&month=1", "/availability", "/auth/admins"):
        assert api.get(path, headers=h).status_code == 403, path
    for method, path, body in (("post", "/roster/generate", {"year": 2027, "month": 9}), ("post", "/leaves/3/approve", None),
                               ("post", "/roster/publish", {"year": 2027, "month": 1}), ("put", "/settings", {"values": {}}),
                               ("post", "/brands", {"name": "Z"}), ("delete", "/employees/1", None),
                               ("put", "/employees/5", {"name": "Hacked"}), ("post", "/roster/reconcile", {"year": 2027, "month": 1}),
                               ("post", "/leaves", {"employee_id": 6, "start_date": str(FUT), "end_date": str(FUT)})):
        r = getattr(api, method)(path, headers=h, **({"json": body} if body is not None else {}))
        assert r.status_code == 403, (path, r.status_code)
    assert api.get("/holidays", headers=h).status_code == 200            # public information
    r = api.post("/me/leaves", headers=h, json={"start_date": str(FUT), "end_date": str(FUT)})
    assert r.status_code == 201 and r.json()["status"] == "Pending"
    assert {l["employee_id"] for l in api.get("/me/leaves", headers=h).json()} == {5}
    assert api.get("/me/roster", params={"year": 2027, "month": 1}, headers=h).status_code == 200
    # and an admin token cannot use /me
    ha = _hdr(api, "Admin", "sani", "sani@123")
    assert api.get("/me/profile", headers=ha).status_code == 403
    assert api.get("/me/profile").status_code == 401


def test_api_forged_or_tampered_tokens_rejected(api):
    h = _hdr(api, "Employee", "Employee 5")
    tok = h["Authorization"].split()[1]
    body, sig = tok.rsplit(".", 1)
    import base64, json
    forged = json.loads(base64.urlsafe_b64decode(body.encode()))
    forged["r"] = "admin"
    fake = base64.urlsafe_b64encode(json.dumps(forged).encode()).decode() + "." + sig
    assert api.get("/employees", headers={"Authorization": f"Bearer {fake}"}).status_code == 401
