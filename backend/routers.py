"""REST endpoints. Thin wrappers over the service layer (all rules live there)."""
import os
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy.orm import Session

from backend import schemas as S
from database.db import get_db
from scheduler import roster_ops as ops
from scheduler.reconcile import reconcile_month
from scheduler.roster_generator import generate_monthly_roster
from scheduler.validation import (
    backup_recommendations, coverage_report, coverage_summary, detect_conflicts, suggest_alternatives,
    validate_assignment,
)
from services import auth, crud, reports, self_service
from services.common import WEEKDAYS

AUTH_ENABLED = os.getenv("AUTH_ENABLED", "true").lower() in ("1", "true", "yes")


# ---------- auth dependencies ----------
ADMIN_ACTOR = {"role": "admin", "username": "anonymous", "employee_id": None}


async def current_user(authorization: Optional[str] = Header(default=None)):
    """Authenticates the request and registers the actor, so the service layer enforces permissions too."""
    if not AUTH_ENABLED:
        actor = ADMIN_ACTOR
    else:
        if not authorization or not authorization.lower().startswith("bearer "):
            auth.set_actor(auth.ANONYMOUS)
            raise HTTPException(401, "Missing bearer token. POST /auth/login first.")
        actor = auth.read_token(authorization.split(" ", 1)[1])
        if not actor:
            auth.set_actor(auth.ANONYMOUS)
            raise HTTPException(401, "Invalid or expired token.")
    auth.set_actor(actor)
    return actor


async def admin_only(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "This endpoint is restricted to administrators.")
    return user


async def employee_only(user=Depends(current_user)):
    if user["role"] != "employee":
        raise HTTPException(403, "This endpoint is only for a logged-in employee.")
    return user


viewer = manager = admin = admin_only      # only two roles exist: Admin (everything) and Employee (own data via /me)
R = lambda prefix, tag: APIRouter(prefix=prefix, tags=[tag])  # noqa: E731

# ---------- auth ----------
auth_r = R("/auth", "Auth")


@auth_r.post("/login")
def login(body: S.LoginIn, db: Session = Depends(get_db)):
    """Admin: username + password (only the authorised admin accounts). Employee: your name (email only if the name is shared)."""
    actor = auth.login(db, body.role, body.username, body.password, body.email)
    return {"access_token": auth.make_token(actor), "token_type": "bearer", "user": actor}


@auth_r.get("/me")
def me(user=Depends(current_user)):
    return user


@auth_r.get("/admins")
def admins(db: Session = Depends(get_db), _=Depends(admin)):
    return auth.list_admins(db)


# ---------- employee self-service ----------
me_r = R("/me", "Employee self-service")


@me_r.get("/profile")
def me_profile(db: Session = Depends(get_db), _=Depends(employee_only)):
    return self_service.my_profile(db)


@me_r.get("/roster")
def me_roster(year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12),
              db: Session = Depends(get_db), _=Depends(employee_only)):
    return self_service.my_roster(db, year, month)


@me_r.get("/leaves")
def me_leaves(db: Session = Depends(get_db), _=Depends(employee_only)):
    return self_service.my_leaves(db)


@me_r.post("/leaves", status_code=201)
def me_leave_submit(b: S.MyLeaveIn, db: Session = Depends(get_db), _=Depends(employee_only)):
    return self_service.submit_my_leave(db, b.start_date, b.end_date, b.leave_type)


@me_r.get("/notifications")
def me_notifications(db: Session = Depends(get_db), _=Depends(employee_only)):
    return self_service.my_notifications(db)


# ---------- dashboard / meta ----------
meta = R("", "Dashboard")


@meta.get("/health")
def health():
    return {"status": "ok"}


@meta.get("/dashboard")
def dashboard(year: int = Query(2027, ge=2000, le=2100), month: int = Query(1, ge=1, le=12),
              db: Session = Depends(get_db), _=Depends(viewer)):
    return reports.dashboard_stats(db, year, month)


@meta.get("/settings")
def get_settings(db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.get_settings(db)


@meta.put("/settings")
def put_settings(body: S.SettingsIn, db: Session = Depends(get_db), _=Depends(admin)):
    return crud.update_settings(db, dict(body.values))


# ---------- pods ----------
pods = R("/pods", "Pods")


@pods.get("")
def pods_list(db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.list_pods(db)


@pods.post("", status_code=201)
def pods_create(b: S.PodIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.create_pod(db, b.name, b.lead_name)


@pods.put("/{pid}")
def pods_update(pid: int, b: S.PodUpdate, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.update_pod(db, pid, b.name, b.lead_name)


@pods.delete("/{pid}")
def pods_delete(pid: int, db: Session = Depends(get_db), _=Depends(admin)):
    return crud.delete_pod(db, pid)


# ---------- employees ----------
emps = R("/employees", "Employees")


@emps.get("")
def emp_list(q: Optional[str] = None, pod_id: Optional[int] = None, brand_id: Optional[int] = None,
             active: Optional[bool] = None, db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.list_employees(db, q, pod_id, brand_id, active)


@emps.post("", status_code=201)
def emp_create(b: S.EmployeeIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.create_employee(db, b.name, b.email, b.pod_id, b.process_ids, b.weekly_offs)


@emps.get("/{eid}")
def emp_get(eid: int, db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.get_employee(db, eid)


@emps.put("/{eid}")
def emp_update(eid: int, b: S.EmployeeUpdate, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.update_employee(db, eid, b.name, b.email, b.pod_id, b.is_active)


@emps.delete("/{eid}")
def emp_delete(eid: int, db: Session = Depends(get_db), _=Depends(admin)):
    return crud.delete_employee(db, eid)


@emps.put("/{eid}/assignments")
def emp_assign(eid: int, b: S.IdList, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_primary_assignments(db, eid, b.process_ids)


@emps.get("/{eid}/availability")
def emp_avail(eid: int, db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.get_availability(db, eid)


@emps.put("/{eid}/availability")
def emp_avail_set(eid: int, b: S.WeeklyOffs, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_weekly_offs(db, eid, b.off_days)


@meta.get("/availability")
def availability_all(db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.availability_matrix(db)


# ---------- brands & processes ----------
brands = R("/brands", "Brands")


@brands.get("")
def brands_list(active: Optional[bool] = None, db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.list_brands(db, active)


@brands.post("", status_code=201)
def brands_create(b: S.BrandIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.create_brand(db, b.name)


@brands.put("/{bid}")
def brands_update(bid: int, b: S.BrandUpdate, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.update_brand(db, bid, b.name, b.is_active)


@brands.delete("/{bid}")
def brands_delete(bid: int, db: Session = Depends(get_db), _=Depends(admin)):
    return crud.delete_brand(db, bid)


procs = R("/processes", "Processes")


@procs.get("")
def procs_list(brand_id: Optional[int] = None, active: Optional[bool] = None,
               db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.list_processes(db, brand_id, active)


@procs.post("", status_code=201)
def procs_create(b: S.ProcessIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.create_process(db, b.brand_id, b.name, b.working_days, b.minimum_staff, b.works_public_holiday)


@procs.put("/{pid}")
def procs_update(pid: int, b: S.ProcessUpdate, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.update_process(db, pid, b.name, b.is_active)


@procs.get("/{pid}/rules")
def procs_rules(pid: int, db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.get_process_rules(db, pid)


@procs.put("/{pid}/rules")
def procs_rules_set(pid: int, b: S.ProcessRules, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_process_rules(db, pid, b.working_days, b.minimum_staff, b.works_public_holiday)


@procs.delete("/{pid}")
def procs_delete(pid: int, db: Session = Depends(get_db), _=Depends(admin)):
    return crud.delete_process(db, pid)


# ---------- leaves / holidays / comp-offs ----------
leaves = R("/leaves", "Leaves")


@leaves.get("")
def leaves_list(status: Optional[str] = None, employee_id: Optional[int] = None,
                db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.list_leaves(db, status, employee_id)


@leaves.post("", status_code=201)
def leaves_create(b: S.LeaveIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.create_leave(db, b.employee_id, b.start_date, b.end_date, b.leave_type)


@leaves.post("/{lid}/approve")
def leaves_approve(lid: int, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_leave_status(db, lid, "Approved")


@leaves.post("/{lid}/reject")
def leaves_reject(lid: int, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_leave_status(db, lid, "Rejected")


hol = R("/holidays", "Public holidays")


@hol.get("")
def hol_list(year: Optional[int] = None, db: Session = Depends(get_db), _=Depends(current_user)):   # public info: any signed-in user
    return crud.list_holidays(db, year)


@hol.post("", status_code=201)
def hol_create(b: S.HolidayIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.create_holiday(db, b.name, b.holiday_date, b.applies_to_all, b.brand_id)


@hol.delete("/{hid}")
def hol_delete(hid: int, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.delete_holiday(db, hid)


comp = R("/comp-offs", "Comp-offs")


@comp.get("")
def comp_list(status: Optional[str] = None, db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.list_comp_offs(db, status)


@comp.post("", status_code=201)
def comp_create(b: S.CompOffIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.create_comp_off(db, b.employee_id, b.earned_on, b.comp_off_date, b.reason)


@comp.post("/{cid}/approve")
def comp_approve(cid: int, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_comp_off_status(db, cid, "Approved")


@comp.post("/{cid}/reject")
def comp_reject(cid: int, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_comp_off_status(db, cid, "Rejected")


# ---------- backups ----------
bk = R("/backups", "Backup resources")


@bk.get("")
def bk_list(status: Optional[str] = None, reserves_only: bool = False,
            db: Session = Depends(get_db), _=Depends(viewer)):
    return crud.list_backups(db, status, reserves_only)


@bk.post("", status_code=201)
def bk_create(b: S.BackupIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.create_backup(db, b.employee_id, b.process_id, b.status, b.emergency_reserve)


@bk.put("/{bid}/status")
def bk_status(bid: int, b: S.StatusIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_backup_status(db, bid, b.status)


@bk.put("/{bid}/reserve")
def bk_reserve(bid: int, b: S.ReserveIn, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.set_backup_reserve(db, bid, b.emergency_reserve)


@bk.delete("/{bid}")
def bk_delete(bid: int, db: Session = Depends(get_db), _=Depends(manager)):
    return crud.delete_backup(db, bid)


# ---------- roster ----------
ro = R("/roster", "Roster")


@ro.post("/generate")
def ro_generate(b: S.GenerateIn, response: Response, db: Session = Depends(get_db), user=Depends(manager)):
    res = generate_monthly_roster(db, b.year, b.month, b.mode, b.confirm_regenerate, user["username"])
    if not res["success"]:
        response.status_code = 409
    res["gaps"] = [{k: (str(v) if isinstance(v, date) else v) for k, v in g.items()
                    if k in ("date", "brand", "process", "required", "assigned", "explanation")} for g in res["gaps"]]
    return res


@ro.get("")
def ro_get(year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12),
           employee_id: Optional[int] = None, brand_id: Optional[int] = None,
           process_id: Optional[int] = None, pod_id: Optional[int] = None,
           date_from: Optional[date] = None, date_to: Optional[date] = None,
           db: Session = Depends(get_db), _=Depends(viewer)):
    return ops.get_roster(db, year, month, employee_id, brand_id, process_id, pod_id, date_from, date_to)


@ro.get("/period")
def ro_period(year: int, month: int, db: Session = Depends(get_db), _=Depends(viewer)):
    return ops.period_info(db, year, month)


@ro.get("/conflicts")
def ro_conflicts(year: int, month: int, db: Session = Depends(get_db), _=Depends(viewer)):
    rows = detect_conflicts(db, year, month)
    return {"count": len(rows), "conflicts": rows}


@ro.get("/coverage")
def ro_coverage(year: int, month: int, only_gaps: bool = False, db: Session = Depends(get_db), _=Depends(viewer)):
    rows = coverage_report(db, year, month)
    out = [r for r in rows if r["status"] == "Gap"] if only_gaps else rows
    return {"summary": coverage_summary(rows), "rows": out}


@ro.get("/alternatives")
def ro_alternatives(process_id: int, roster_date: date, exclude_employee_id: Optional[int] = None,
                    db: Session = Depends(get_db), _=Depends(viewer)):
    return suggest_alternatives(db, process_id, roster_date, exclude_employee_id)


@ro.post("/validate")
def ro_validate(b: S.ValidateIn, db: Session = Depends(get_db), _=Depends(viewer)):
    return validate_assignment(db, b.employee_id, b.process_id, b.roster_date, b.ignore_entry_id)


@ro.post("/entries", status_code=201)
def ro_add(b: S.EntryAdd, db: Session = Depends(get_db), user=Depends(manager)):
    return ops.add_assignment(db, b.employee_id, b.process_id, b.roster_date, user["username"], b.note)


@ro.put("/entries/{eid}")
def ro_edit(eid: int, b: S.EntryEdit, db: Session = Depends(get_db), user=Depends(manager)):
    return ops.edit_assignment(db, eid, b.employee_id, user["username"], b.note)


@ro.delete("/entries/{eid}")
def ro_remove(eid: int, db: Session = Depends(get_db), user=Depends(manager)):
    return ops.remove_assignment(db, eid, user["username"])


@ro.post("/publish")
def ro_publish(b: S.PeriodIn, db: Session = Depends(get_db), user=Depends(manager)):
    return ops.publish_roster(db, b.year, b.month, user["username"])


@ro.post("/unpublish")
def ro_unpublish(b: S.PeriodIn, db: Session = Depends(get_db), user=Depends(admin)):
    return ops.unpublish_roster(db, b.year, b.month, user["username"])


@ro.post("/reconcile")
def ro_reconcile(b: S.PeriodIn, response: Response, db: Session = Depends(get_db), user=Depends(manager)):
    """Replace/remove invalid entries of a Draft month so the roster matches current leaves, offs, holidays, etc."""
    res = reconcile_month(db, b.year, b.month, user["username"], "API reconcile")
    if not res["success"]:
        response.status_code = 409
    return res


@ro.get("/backup-recommendations")
def ro_backup_recs(year: int, month: int, db: Session = Depends(get_db), _=Depends(viewer)):
    """Recommendations only - nothing is created."""
    return backup_recommendations(db, year, month)


@ro.get("/audit")
def ro_audit(year: Optional[int] = None, month: Optional[int] = None, limit: int = Query(200, le=1000),
             db: Session = Depends(get_db), _=Depends(viewer)):
    return ops.audit_log(db, year, month, limit)


# ---------- report exports ----------
rep = R("/reports", "Reports")
_REPORT_KEYS = {"employee": "Employee-wise", "brand": "Brand-wise", "process": "Process-wise coverage",
                "pod": "Pod-wise", "roster": "Monthly roster"}


@rep.get("/{name}")
def report_export(name: str, year: int, month: int, format: str = Query("csv", pattern="^(csv|xlsx|pdf|json)$"),
                  db: Session = Depends(get_db), _=Depends(viewer)):
    if name not in _REPORT_KEYS:
        raise HTTPException(404, f"Unknown report. Choose one of {list(_REPORT_KEYS)}.")
    title = _REPORT_KEYS[name]
    df = reports.REPORTS[title](db, year, month)
    fname = f"rosteriq_{name}_{year}-{month:02d}"
    if format == "json":
        return df.astype(str).to_dict(orient="records")
    if format == "csv":
        return Response(reports.to_csv_bytes(df), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})
    if format == "xlsx":
        return Response(reports.to_excel_bytes({title: df}),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{fname}.xlsx"'})
    return Response(reports.to_pdf_bytes(title, df, f"{year}-{month:02d}"), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{fname}.pdf"'})


ALL_ROUTERS = [auth_r, me_r, meta, pods, emps, brands, procs, leaves, hol, comp, bk, ro, rep]
