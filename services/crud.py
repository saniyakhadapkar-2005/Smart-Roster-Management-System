"""CRUD + validation for all master data. No business data is hardcoded here."""
import re
from collections import defaultdict
from datetime import date

from sqlalchemy import func

from database.models import (
    AppSetting, Assignment, Availability, BackupAssignment, Brand, CompOff, CoverageRule,
    Employee, Leave, LeaveAudit, Pod, Process, ProcessWorkingRule, PublicHoliday, RosterEntry,
)
from services.auth import actor_name, check_self_or_admin, get_actor, require_admin
from services.common import (
    BACKUP_STATUSES, Conflict, NotFound, PermissionDenied, REQUEST_STATUSES, ServiceError, WEEKDAYS,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _get(db, model, ident, label):
    obj = db.get(model, ident)
    if not obj:
        raise NotFound(label, ident)
    return obj


def _clean_name(name, label="Name"):
    name = (name or "").strip()
    if not name:
        raise ServiceError(f"{label} is required.")
    return name


def _roster_count(db, **filters):
    q = db.query(func.count(RosterEntry.id))
    for k, v in filters.items():
        q = q.filter(getattr(RosterEntry, k) == v)
    return q.scalar()


# =============== PODS ===============
@require_admin
def list_pods(db):
    counts = dict(db.query(Employee.pod_id, func.count(Employee.id)).group_by(Employee.pod_id).all())
    return [{"id": p.id, "name": p.name, "lead_name": p.lead_name, "employee_count": counts.get(p.id, 0)}
            for p in db.query(Pod).order_by(Pod.id).all()]


@require_admin
def create_pod(db, name, lead_name):
    name, lead = _clean_name(name, "Pod name"), _clean_name(lead_name, "Pod lead")
    if db.query(Pod).filter(func.lower(Pod.name) == name.lower()).first():
        raise Conflict(f"Pod '{name}' already exists.")
    p = Pod(name=name, lead_name=lead)
    db.add(p)
    db.commit()
    return {"id": p.id, "name": p.name, "lead_name": p.lead_name}


@require_admin
def update_pod(db, pod_id, name=None, lead_name=None):
    p = _get(db, Pod, pod_id, "Pod")
    if name is not None:
        name = _clean_name(name, "Pod name")
        dup = db.query(Pod).filter(func.lower(Pod.name) == name.lower(), Pod.id != pod_id).first()
        if dup:
            raise Conflict(f"Pod '{name}' already exists.")
        p.name = name
    if lead_name is not None:
        p.lead_name = _clean_name(lead_name, "Pod lead")
    db.commit()
    return {"id": p.id, "name": p.name, "lead_name": p.lead_name}


@require_admin
def delete_pod(db, pod_id):
    p = _get(db, Pod, pod_id, "Pod")
    n = db.query(Employee).filter_by(pod_id=pod_id).count()
    if n:
        raise Conflict(f"Pod '{p.name}' still has {n} employee(s). Move them to another pod first.")
    db.delete(p)
    db.commit()
    return {"message": f"Pod '{p.name}' deleted."}


# =============== EMPLOYEES ===============
def _employee_dict(e, pods, assigns, backups, offs, procs, brands):
    return {
        "id": e.id, "name": e.name, "email": e.email, "pod_id": e.pod_id,
        "pod": pods.get(e.pod_id), "is_active": e.is_active,
        "primary": [f"{brands[procs[p].brand_id]} / {procs[p].name}" for p in assigns.get(e.id, []) if p in procs],
        "primary_process_ids": list(assigns.get(e.id, [])),
        "backup": [f"{brands[procs[p].brand_id]} / {procs[p].name} ({s})" for p, s in backups.get(e.id, []) if p in procs],
        "weekly_offs": offs.get(e.id, []),
    }


def _list_employees(db, q=None, pod_id=None, brand_id=None, active=None):
    pods = {p.id: p.name for p in db.query(Pod).all()}
    brands = {b.id: b.name for b in db.query(Brand).all()}
    procs = {p.id: p for p in db.query(Process).all()}
    assigns, backups, offs = defaultdict(list), defaultdict(list), defaultdict(list)
    for a in db.query(Assignment).order_by(Assignment.process_id).all():
        assigns[a.employee_id].append(a.process_id)
    for b in db.query(BackupAssignment).all():
        backups[b.employee_id].append((b.process_id, b.status))
    order = {d: i for i, d in enumerate(WEEKDAYS)}
    for a in db.query(Availability).filter_by(is_available=False).all():
        offs[a.employee_id].append(a.weekday)
    for v in offs.values():
        v.sort(key=lambda d: order.get(d, 9))
    query = db.query(Employee)
    if pod_id:
        query = query.filter(Employee.pod_id == pod_id)
    if active is not None:
        query = query.filter(Employee.is_active == active)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter((Employee.name.ilike(like)) | (Employee.email.ilike(like)))
    rows = [_employee_dict(e, pods, assigns, backups, offs, procs, brands) for e in query.order_by(Employee.id).all()]
    if brand_id:
        rows = [r for r in rows if any(procs[p].brand_id == brand_id for p in r["primary_process_ids"])]
    return rows


list_employees = require_admin(_list_employees)


def get_employee(db, employee_id):
    check_self_or_admin(employee_id)          # an employee may only read their own record
    _get(db, Employee, employee_id, "Employee")
    rows = [r for r in _list_employees(db) if r["id"] == employee_id]
    return rows[0]


def _check_email(db, email, exclude_id=None):
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise ServiceError("A valid email address is required.")
    q = db.query(Employee).filter(func.lower(Employee.email) == email)
    if exclude_id:
        q = q.filter(Employee.id != exclude_id)
    if q.first():
        raise Conflict(f"An employee with email '{email}' already exists.")
    return email


@require_admin
def create_employee(db, name, email, pod_id=None, process_ids=None, weekly_offs=None):
    name, email = _clean_name(name), _check_email(db, email)
    if pod_id is not None:
        _get(db, Pod, pod_id, "Pod")
    offs = set(weekly_offs or [])
    if not offs <= set(WEEKDAYS):
        raise ServiceError(f"Weekly offs must be from {WEEKDAYS}.")
    e = Employee(name=name, email=email, pod_id=pod_id, is_active=True)
    db.add(e)
    db.flush()
    for d in WEEKDAYS:
        db.add(Availability(employee_id=e.id, weekday=d, is_available=d not in offs))
    db.commit()
    if process_ids:
        set_primary_assignments(db, e.id, process_ids)
    return get_employee(db, e.id)


@require_admin
def update_employee(db, employee_id, name=None, email=None, pod_id=None, is_active=None, clear_pod=False):
    e = _get(db, Employee, employee_id, "Employee")
    if name is not None:
        e.name = _clean_name(name)
    if email is not None:
        e.email = _check_email(db, email, employee_id)
    if pod_id is not None:
        _get(db, Pod, pod_id, "Pod")
        e.pod_id = pod_id
    if clear_pod:
        e.pod_id = None
    if is_active is not None:
        e.is_active = is_active
    db.commit()
    return get_employee(db, employee_id)


@require_admin
def delete_employee(db, employee_id):
    """Hard-delete when the employee has no roster history; otherwise deactivate (keeps history/audit)."""
    e = _get(db, Employee, employee_id, "Employee")
    if _roster_count(db, employee_id=employee_id):
        e.is_active = False
        db.commit()
        return {"message": f"{e.name} has roster history, so the employee was deactivated instead of deleted.",
                "deleted": False}
    for m in (Assignment, Availability, Leave, CompOff, BackupAssignment):
        db.query(m).filter_by(employee_id=employee_id).delete()
    db.delete(e)
    db.commit()
    return {"message": f"{e.name} deleted.", "deleted": True}


@require_admin
def set_primary_assignments(db, employee_id, process_ids):
    _get(db, Employee, employee_id, "Employee")
    wanted = set(process_ids or [])
    procs = {p.id: p for p in db.query(Process).filter(Process.id.in_(wanted)).all()} if wanted else {}
    missing = wanted - set(procs)
    if missing:
        raise NotFound("Process", sorted(missing))
    clash = db.query(BackupAssignment).filter(BackupAssignment.employee_id == employee_id,
                                              BackupAssignment.process_id.in_(wanted)).all() if wanted else []
    if clash:
        raise Conflict("Employee is already a backup for a selected process; remove the backup assignment first.")
    current = {a.process_id: a for a in db.query(Assignment).filter_by(employee_id=employee_id).all()}
    for pid, a in current.items():
        if pid not in wanted:
            db.delete(a)
    for pid in wanted - set(current):
        db.add(Assignment(employee_id=employee_id, brand_id=procs[pid].brand_id, process_id=pid))
    db.commit()
    return get_employee(db, employee_id)


# =============== AVAILABILITY ===============
@require_admin
def get_availability(db, employee_id):
    _get(db, Employee, employee_id, "Employee")
    rows = {a.weekday: a.is_available for a in db.query(Availability).filter_by(employee_id=employee_id).all()}
    return {d: rows.get(d, True) for d in WEEKDAYS}


@require_admin
def set_weekly_offs(db, employee_id, off_days):
    _get(db, Employee, employee_id, "Employee")
    offs = set(off_days or [])
    if not offs <= set(WEEKDAYS):
        raise ServiceError(f"Weekly offs must be from {WEEKDAYS}.")
    rows = {a.weekday: a for a in db.query(Availability).filter_by(employee_id=employee_id).all()}
    for d in WEEKDAYS:
        if d in rows:
            rows[d].is_available = d not in offs
        else:
            db.add(Availability(employee_id=employee_id, weekday=d, is_available=d not in offs))
    db.commit()
    return get_availability(db, employee_id)


@require_admin
def availability_matrix(db):
    emps = {e.id: e.name for e in db.query(Employee).order_by(Employee.id).all()}
    grid = {i: {d: True for d in WEEKDAYS} for i in emps}
    for a in db.query(Availability).all():
        if a.employee_id in grid:
            grid[a.employee_id][a.weekday] = a.is_available
    return [{"employee_id": i, "employee": emps[i], **{d: ("Available" if v else "OFF") for d, v in g.items()}}
            for i, g in grid.items()]


# =============== BRANDS / PROCESSES ===============
def _process_rules(db, process_id):
    rules = {r.weekday: r for r in db.query(ProcessWorkingRule).filter_by(process_id=process_id).all()}
    cov = db.query(CoverageRule).filter_by(process_id=process_id).first()
    return {
        "working_days": [d for d in WEEKDAYS if d in rules and rules[d].is_working_day],
        "minimum_staff": {d: rules[d].minimum_staff for d in WEEKDAYS if d in rules},
        "works_public_holiday": bool(cov.works_public_holiday) if cov else False,
    }


@require_admin
def list_processes(db, brand_id=None, active=None):
    brands = {b.id: b.name for b in db.query(Brand).all()}
    q = db.query(Process)
    if brand_id:
        q = q.filter(Process.brand_id == brand_id)
    if active is not None:
        q = q.filter(Process.is_active == active)
    out = []
    for p in q.order_by(Process.brand_id, Process.id).all():
        r = _process_rules(db, p.id)
        mins = list(r["minimum_staff"].values()) or [0]
        out.append({"id": p.id, "name": p.name, "brand_id": p.brand_id, "brand": brands.get(p.brand_id),
                    "is_active": p.is_active, "working_days": r["working_days"],
                    "max_minimum_staff": max(mins), "works_public_holiday": r["works_public_holiday"]})
    return out


@require_admin
def list_brands(db, active=None):
    q = db.query(Brand)
    if active is not None:
        q = q.filter(Brand.is_active == active)
    pc = dict(db.query(Process.brand_id, func.count(Process.id)).group_by(Process.brand_id).all())
    emp = {}
    for b, c in db.query(Assignment.brand_id, func.count(func.distinct(Assignment.employee_id))).group_by(Assignment.brand_id):
        emp[b] = c
    return [{"id": b.id, "name": b.name, "is_active": b.is_active, "process_count": pc.get(b.id, 0),
             "employee_count": emp.get(b.id, 0)} for b in q.order_by(Brand.id).all()]


@require_admin
def create_brand(db, name):
    name = _clean_name(name, "Brand name")
    if db.query(Brand).filter(func.lower(Brand.name) == name.lower()).first():
        raise Conflict(f"Brand '{name}' already exists.")
    b = Brand(name=name, is_active=True)
    db.add(b)
    db.commit()
    return {"id": b.id, "name": b.name, "is_active": True}


@require_admin
def update_brand(db, brand_id, name=None, is_active=None):
    b = _get(db, Brand, brand_id, "Brand")
    if name is not None:
        name = _clean_name(name, "Brand name")
        if db.query(Brand).filter(func.lower(Brand.name) == name.lower(), Brand.id != brand_id).first():
            raise Conflict(f"Brand '{name}' already exists.")
        b.name = name
    if is_active is not None:
        b.is_active = is_active
    db.commit()
    return {"id": b.id, "name": b.name, "is_active": b.is_active}


@require_admin
def delete_brand(db, brand_id):
    b = _get(db, Brand, brand_id, "Brand")
    if _roster_count(db, brand_id=brand_id):
        b.is_active = False
        db.commit()
        return {"message": f"Brand '{b.name}' has roster history, so it was deactivated instead of deleted.", "deleted": False}
    for p in db.query(Process).filter_by(brand_id=brand_id).all():
        _delete_process_rows(db, p.id)
    db.query(PublicHoliday).filter_by(brand_id=brand_id).delete()
    db.delete(b)
    db.commit()
    return {"message": f"Brand '{b.name}' deleted.", "deleted": True}


@require_admin
def set_process_rules(db, process_id, working_days, minimum_staff=1, works_public_holiday=False):
    """Replace the weekday rules of a process. minimum_staff: int (all days) or {weekday: int}."""
    p = _get(db, Process, process_id, "Process")
    days = set(working_days or [])
    if not days <= set(WEEKDAYS):
        raise ServiceError(f"Working days must be from {WEEKDAYS}.")
    if not days:
        raise ServiceError("A process needs at least one working day (deactivate it to close the process).")
    per_day = minimum_staff if isinstance(minimum_staff, dict) else {d: minimum_staff for d in WEEKDAYS}
    for d, v in per_day.items():
        if not isinstance(v, int) or v < 0 or v > 50:
            raise ServiceError(f"Minimum staff for {d} must be a whole number between 0 and 50.")
    rules = {r.weekday: r for r in db.query(ProcessWorkingRule).filter_by(process_id=p.id).all()}
    for d in WEEKDAYS:
        r = rules.get(d) or ProcessWorkingRule(process_id=p.id, weekday=d)
        r.is_working_day = d in days
        r.minimum_staff = int(per_day.get(d, per_day.get("default", 1)))
        db.add(r)
    cov = db.query(CoverageRule).filter_by(process_id=p.id).first() or CoverageRule(process_id=p.id)
    cov.works_sunday = "Sunday" in days
    cov.works_public_holiday = bool(works_public_holiday)
    cov.minimum_staff = max(per_day.values()) if per_day else 1
    db.add(cov)
    db.commit()
    return _process_rules(db, p.id)


@require_admin
def get_process_rules(db, process_id):
    _get(db, Process, process_id, "Process")
    return _process_rules(db, process_id)


@require_admin
def create_process(db, brand_id, name, working_days=None, minimum_staff=1, works_public_holiday=False):
    _get(db, Brand, brand_id, "Brand")
    name = _clean_name(name, "Process name")
    if db.query(Process).filter(Process.brand_id == brand_id, func.lower(Process.name) == name.lower()).first():
        raise Conflict(f"This brand already has a process called '{name}'.")
    p = Process(name=name, brand_id=brand_id, is_active=True)
    db.add(p)
    db.flush()
    set_process_rules(db, p.id, working_days or WEEKDAYS[:6], minimum_staff, works_public_holiday)
    return {"id": p.id, "name": p.name, "brand_id": brand_id, **_process_rules(db, p.id)}


@require_admin
def update_process(db, process_id, name=None, is_active=None):
    p = _get(db, Process, process_id, "Process")
    if name is not None:
        p.name = _clean_name(name, "Process name")
    if is_active is not None:
        p.is_active = is_active
    db.commit()
    return {"id": p.id, "name": p.name, "brand_id": p.brand_id, "is_active": p.is_active}


def _delete_process_rows(db, process_id):
    for m in (ProcessWorkingRule, CoverageRule, Assignment, BackupAssignment):
        db.query(m).filter_by(process_id=process_id).delete()
    db.query(Process).filter_by(id=process_id).delete()


@require_admin
def delete_process(db, process_id):
    p = _get(db, Process, process_id, "Process")
    if _roster_count(db, process_id=process_id):
        p.is_active = False
        db.commit()
        return {"message": f"Process '{p.name}' has roster history, so it was closed (deactivated) instead of deleted.",
                "deleted": False}
    _delete_process_rows(db, process_id)
    db.commit()
    return {"message": f"Process '{p.name}' deleted.", "deleted": True}


# =============== LEAVES ===============
def _affected_roster(db, employee_id, start, end):
    return db.query(RosterEntry).filter(RosterEntry.employee_id == employee_id,
                                        RosterEntry.roster_date >= start, RosterEntry.roster_date <= end).count()


def _leave_audit(db, leave, action, details=None):
    db.add(LeaveAudit(leave_id=leave.id, employee_id=leave.employee_id, action=action,
                      performed_by=actor_name(), details=details))


def list_leaves(db, status=None, employee_id=None):
    """Admins see all leaves; an employee only ever sees their own."""
    a = get_actor()
    if a is not None and a.get("role") != "admin":
        if a.get("role") != "employee":
            raise PermissionDenied()
        employee_id = a["employee_id"]
    names = {e.id: e.name for e in db.query(Employee).all()}
    q = db.query(Leave)
    if status:
        q = q.filter(Leave.status == status)
    if employee_id:
        q = q.filter(Leave.employee_id == employee_id)
    return [{"id": l.id, "employee_id": l.employee_id, "employee": names.get(l.employee_id),
             "start_date": l.start_date, "end_date": l.end_date, "leave_type": l.leave_type,
             "status": l.status, "days": (l.end_date - l.start_date).days + 1}
            for l in q.order_by(Leave.start_date.desc(), Leave.id.desc()).all()]


def create_leave(db, employee_id, start_date, end_date, leave_type="Planned Leave"):
    """Employees can only request leave for themselves; every request starts as Pending."""
    a = get_actor()
    if a is not None:
        if a.get("role") == "employee":
            if employee_id not in (None, a["employee_id"]):
                raise PermissionDenied("You can only submit leave requests for yourself.")
            employee_id = a["employee_id"]
        elif a.get("role") != "admin":
            raise PermissionDenied()
    emp = _get(db, Employee, employee_id, "Employee")
    if not emp.is_active:
        raise ServiceError("Inactive employees cannot request leave.")
    if not start_date or not end_date:
        raise ServiceError("Both a start date and an end date are required.")
    if end_date < start_date:
        raise ServiceError("Leave end date cannot be before the start date.")
    if (end_date - start_date).days > 60:
        raise ServiceError("A single leave request cannot exceed 61 days.")
    if a is not None and a.get("role") == "employee" and start_date < date.today():
        raise ServiceError("Leave cannot start in the past. Ask an administrator to record past leave.")
    overlap = db.query(Leave).filter(Leave.employee_id == employee_id, Leave.status != "Rejected",
                                     Leave.start_date <= end_date, Leave.end_date >= start_date).first()
    if overlap:
        raise Conflict(f"Overlaps an existing {overlap.status.lower()} leave ({overlap.start_date} to {overlap.end_date}).")
    l = Leave(employee_id=employee_id, start_date=start_date, end_date=end_date,
              leave_type=_clean_name(leave_type, "Leave type"), status="Pending")
    db.add(l)
    db.flush()
    _leave_audit(db, l, "SUBMITTED", f"{start_date} to {end_date}")
    db.commit()
    return {"id": l.id, "status": l.status, "message": "Leave request submitted (Pending approval)."}


@require_admin
def set_leave_status(db, leave_id, status):
    if status not in REQUEST_STATUSES:
        raise ServiceError(f"Status must be one of {REQUEST_STATUSES}.")
    l = _get(db, Leave, leave_id, "Leave")
    a = get_actor()
    if a is not None and a.get("employee_id") == l.employee_id:
        raise PermissionDenied("Nobody can approve or reject their own leave.")
    previous = l.status
    l.status = status
    _leave_audit(db, l, status.upper(), f"{previous} -> {status}")
    db.commit()
    msg = f"Leave {status.lower()}."
    n = 0
    if status == "Approved":
        n = _affected_roster(db, l.employee_id, l.start_date, l.end_date)
        msg += _reconcile_note(db, l.start_date, l.end_date, f"leave #{l.id}")
    return {"id": l.id, "status": l.status, "message": msg, "roster_entries_affected": n}


def _reconcile_note(db, start, end, why):
    """After an approval, re-validate every affected Draft month so the roster respects it. Published months are never touched."""
    from scheduler.reconcile import reconcile_range
    out = reconcile_range(db, start, end, reason=why)
    return (" " + out) if out else ""


# =============== HOLIDAYS ===============
def list_holidays(db, year=None):
    brands = {b.id: b.name for b in db.query(Brand).all()}
    q = db.query(PublicHoliday)
    if year:
        q = q.filter(PublicHoliday.holiday_date >= date(year, 1, 1), PublicHoliday.holiday_date <= date(year, 12, 31))
    return [{"id": h.id, "name": h.name, "holiday_date": h.holiday_date, "applies_to_all": h.applies_to_all,
             "brand_id": h.brand_id, "brand": brands.get(h.brand_id) if h.brand_id else "All brands"}
            for h in q.order_by(PublicHoliday.holiday_date).all()]


@require_admin
def create_holiday(db, name, holiday_date, applies_to_all=True, brand_id=None):
    name = _clean_name(name, "Holiday name")
    if applies_to_all:
        brand_id = None
    else:
        if not brand_id:
            raise ServiceError("Choose a brand for a brand-specific holiday.")
        _get(db, Brand, brand_id, "Brand")
    if db.query(PublicHoliday).filter_by(holiday_date=holiday_date, brand_id=brand_id).first():
        raise Conflict("A holiday already exists for this date/brand.")
    h = PublicHoliday(name=name, holiday_date=holiday_date, applies_to_all=applies_to_all, brand_id=brand_id)
    db.add(h)
    db.commit()
    return {"id": h.id, "message": "Holiday added."}


@require_admin
def delete_holiday(db, holiday_id):
    h = _get(db, PublicHoliday, holiday_id, "Holiday")
    db.delete(h)
    db.commit()
    return {"message": f"Holiday '{h.name}' deleted."}


# =============== COMP-OFFS ===============
@require_admin
def list_comp_offs(db, status=None):
    names = {e.id: e.name for e in db.query(Employee).all()}
    q = db.query(CompOff)
    if status:
        q = q.filter(CompOff.status == status)
    return [{"id": c.id, "employee_id": c.employee_id, "employee": names.get(c.employee_id),
             "earned_on": c.earned_on, "comp_off_date": c.comp_off_date, "reason": c.reason, "status": c.status}
            for c in q.order_by(CompOff.comp_off_date.desc()).all()]


@require_admin
def create_comp_off(db, employee_id, earned_on, comp_off_date, reason):
    _get(db, Employee, employee_id, "Employee")
    if comp_off_date < earned_on:
        raise ServiceError("The comp-off date cannot be before the date the extra work was done.")
    if db.query(CompOff).filter(CompOff.employee_id == employee_id, CompOff.comp_off_date == comp_off_date,
                                CompOff.status != "Rejected").first():
        raise Conflict("The employee already has a comp-off request for this date.")
    c = CompOff(employee_id=employee_id, earned_on=earned_on, comp_off_date=comp_off_date,
                reason=_clean_name(reason, "Reason"), status="Pending")
    db.add(c)
    db.commit()
    return {"id": c.id, "status": c.status, "message": "Comp-off request submitted (Pending approval)."}


@require_admin
def set_comp_off_status(db, comp_off_id, status):
    if status not in REQUEST_STATUSES:
        raise ServiceError(f"Status must be one of {REQUEST_STATUSES}.")
    c = _get(db, CompOff, comp_off_id, "Comp-off")
    a = get_actor()
    if a is not None and a.get("employee_id") == c.employee_id:
        raise PermissionDenied("Nobody can approve or reject their own comp-off.")
    c.status = status
    db.commit()
    n = _affected_roster(db, c.employee_id, c.comp_off_date, c.comp_off_date) if status == "Approved" else 0
    msg = f"Comp-off {status.lower()}."
    if status == "Approved":
        msg += _reconcile_note(db, c.comp_off_date, c.comp_off_date, f"comp-off #{c.id}")
    return {"id": c.id, "status": c.status, "message": msg, "roster_entries_affected": n}


# =============== BACKUP RESOURCES ===============
@require_admin
def list_backups(db, status=None, reserves_only=False):
    emps = {e.id: e for e in db.query(Employee).all()}
    brands = {b.id: b.name for b in db.query(Brand).all()}
    procs = {p.id: p.name for p in db.query(Process).all()}
    q = db.query(BackupAssignment)
    if status:
        q = q.filter(BackupAssignment.status == status)
    if reserves_only:
        q = q.filter(BackupAssignment.is_emergency_reserve == True)  # noqa: E712
    return [{"id": b.id, "employee_id": b.employee_id, "employee": emps[b.employee_id].name if b.employee_id in emps else "?",
             "brand_id": b.brand_id, "brand": brands.get(b.brand_id), "process_id": b.process_id,
             "process": procs.get(b.process_id), "status": b.status, "emergency_reserve": b.is_emergency_reserve,
             "created_at": b.created_at} for b in q.order_by(BackupAssignment.id).all()]


@require_admin
def create_backup(db, employee_id, process_id, status="Pending Training", emergency_reserve=False):
    emp = _get(db, Employee, employee_id, "Employee")
    proc = _get(db, Process, process_id, "Process")
    if status not in BACKUP_STATUSES:
        raise ServiceError(f"Status must be one of {BACKUP_STATUSES}.")
    if not emp.is_active:
        raise ServiceError("Inactive employees cannot be backup resources.")
    if db.query(BackupAssignment).filter_by(employee_id=employee_id, process_id=process_id).first():
        raise Conflict("This employee is already a backup for this process.")
    if db.query(Assignment).filter_by(employee_id=employee_id, process_id=process_id).first():
        raise Conflict("This employee is already a PRIMARY resource for this process - backups are kept separate.")
    b = BackupAssignment(employee_id=employee_id, brand_id=proc.brand_id, process_id=process_id,
                         status=status, is_emergency_reserve=bool(emergency_reserve))
    db.add(b)
    db.commit()
    return {"id": b.id, "message": f"Backup assignment created with status '{status}'."}


@require_admin
def set_backup_status(db, backup_id, status):
    if status not in BACKUP_STATUSES:
        raise ServiceError(f"Status must be one of {BACKUP_STATUSES}.")
    b = _get(db, BackupAssignment, backup_id, "Backup assignment")
    b.status = status
    db.commit()
    return {"id": b.id, "status": b.status, "message": f"Backup status set to '{status}'."}


@require_admin
def set_backup_reserve(db, backup_id, emergency_reserve):
    b = _get(db, BackupAssignment, backup_id, "Backup assignment")
    b.is_emergency_reserve = bool(emergency_reserve)
    db.commit()
    return {"id": b.id, "emergency_reserve": b.is_emergency_reserve}


@require_admin
def delete_backup(db, backup_id):
    b = _get(db, BackupAssignment, backup_id, "Backup assignment")
    db.delete(b)
    db.commit()
    return {"message": "Backup assignment removed."}


# =============== SETTINGS ===============
@require_admin
def get_settings(db):
    return {s.key: s.value for s in db.query(AppSetting).order_by(AppSetting.key).all()}


@require_admin
def update_settings(db, values):
    if "max_consecutive_days" in values:
        try:
            n = int(values["max_consecutive_days"])
        except (TypeError, ValueError):
            raise ServiceError("max_consecutive_days must be a whole number.")
        if not 1 <= n <= 13:
            raise ServiceError("max_consecutive_days must be between 1 and 13.")
        values["max_consecutive_days"] = str(n)
    for k, v in values.items():
        row = db.get(AppSetting, k)
        if not row:
            raise ServiceError(f"Unknown setting '{k}'.")
        row.value = str(v).lower() if isinstance(v, bool) else str(v)
    db.commit()
    return get_settings(db)
