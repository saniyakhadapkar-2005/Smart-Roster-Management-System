"""Roster reads, validated manual edits, audit trail and publish workflow."""
from database.models import (
    Brand, Employee, Pod, Process, RosterAudit, RosterEntry, RosterPeriod, _now,
)
from scheduler import context as C
from scheduler.context import RosterContext, get_bool_setting, month_bounds
from scheduler.validation import coverage_report, coverage_summary, detect_conflicts
from services.auth import require_admin
from services.common import Conflict, NotFound, ServiceError


# ---------- periods ----------
def get_period(db, year, month):
    return db.query(RosterPeriod).filter_by(year=year, month=month).first()


def period_info(db, year, month):
    p = get_period(db, year, month)
    start, end = month_bounds(year, month)
    n = db.query(RosterEntry).filter(RosterEntry.roster_date >= start, RosterEntry.roster_date <= end).count()
    return {"year": year, "month": month, "status": p.status if p else "Not generated", "entries": n,
            "generated_at": p.generated_at if p else None, "published_at": p.published_at if p else None,
            "published_by": p.published_by if p else None}


def _require_draft(db, d):
    p = get_period(db, d.year, d.month)
    if p and p.status == "Published":
        raise Conflict(f"The roster for {d:%B %Y} is Published and cannot be edited. Unpublish it first.")


def _issues_payload(issues):
    return [{"type": C.CODE_LABELS.get(c, c), "reason": r} for c, r in issues]


# ---------- reads ----------
@require_admin
def get_roster(db, year, month, employee_id=None, brand_id=None, process_id=None, pod_id=None,
               date_from=None, date_to=None):
    start, end = month_bounds(year, month)
    q = db.query(RosterEntry).filter(RosterEntry.roster_date >= max(start, date_from or start),
                                     RosterEntry.roster_date <= min(end, date_to or end))
    if employee_id:
        q = q.filter(RosterEntry.employee_id == employee_id)
    if brand_id:
        q = q.filter(RosterEntry.brand_id == brand_id)
    if process_id:
        q = q.filter(RosterEntry.process_id == process_id)
    emps = {e.id: e for e in db.query(Employee).all()}
    if pod_id:
        q = q.filter(RosterEntry.employee_id.in_([i for i, e in emps.items() if e.pod_id == pod_id]))
    pods = {p.id: p.name for p in db.query(Pod).all()}
    brands = {b.id: b.name for b in db.query(Brand).all()}
    procs = {p.id: p.name for p in db.query(Process).all()}
    rows = []
    for e in q.order_by(RosterEntry.roster_date, RosterEntry.brand_id, RosterEntry.process_id).all():
        emp = emps.get(e.employee_id)
        rows.append({
            "entry_id": e.id, "date": e.roster_date, "weekday": e.roster_date.strftime("%a"),
            "employee_id": e.employee_id, "employee": emp.name if emp else "?",
            "pod_id": emp.pod_id if emp else None, "pod": pods.get(emp.pod_id) if emp else None,
            "brand_id": e.brand_id, "brand": brands.get(e.brand_id), "process_id": e.process_id,
            "process": procs.get(e.process_id), "source": e.source, "status": e.status,
        })
    return rows


# ---------- audit ----------
def _audit(db, action, user, entry=None, old_employee_id=None, details=None, d=None):
    db.add(RosterAudit(
        action=action, performed_by=user or "system", details=details,
        roster_date=entry.roster_date if entry else d, entry_id=entry.id if entry else None,
        employee_id=entry.employee_id if entry else None, old_employee_id=old_employee_id,
        brand_id=entry.brand_id if entry else None, process_id=entry.process_id if entry else None))


@require_admin
def audit_log(db, year=None, month=None, limit=200):
    q = db.query(RosterAudit)
    if year and month:
        s, e = month_bounds(year, month)
        q = q.filter(RosterAudit.roster_date >= s, RosterAudit.roster_date <= e)
    emps = {e.id: e.name for e in db.query(Employee).all()}
    procs = {p.id: p.name for p in db.query(Process).all()}
    return [{
        "id": a.id, "when": a.performed_at, "action": a.action, "by": a.performed_by, "date": a.roster_date,
        "employee": emps.get(a.employee_id), "previous_employee": emps.get(a.old_employee_id),
        "process": procs.get(a.process_id), "details": a.details,
    } for a in q.order_by(RosterAudit.id.desc()).limit(limit).all()]


# ---------- manual editing (always validated) ----------
def _validated_ctx(db, employee_id, process_id, d, ignore_entry_id=None):
    ctx = RosterContext(db, d, d)
    ignore = [ctx.entries[ignore_entry_id]] if ignore_entry_id in ctx.entries else []
    role, issues = ctx.check_assignment(employee_id, process_id, d, ignore=ignore)
    dup = [x for x in ctx.by_proc_date.get((process_id, d), [])
           if x.employee_id == employee_id and x.id != ignore_entry_id]
    if dup:
        issues.append((C.DUPLICATE, "This employee is already rostered on this process for this date."))
    return ctx, role, issues


@require_admin
def edit_assignment(db, entry_id, new_employee_id, user="system", note=""):
    entry = db.get(RosterEntry, entry_id)
    if not entry:
        raise NotFound("Roster entry", entry_id)
    _require_draft(db, entry.roster_date)
    if new_employee_id == entry.employee_id:
        raise ServiceError("The entry already has this employee - nothing to change.", 400)
    _, role, issues = _validated_ctx(db, new_employee_id, entry.process_id, entry.roster_date, entry_id)
    if issues:
        raise Conflict("Assignment rejected - it would create a conflict.", _issues_payload(issues))
    old = entry.employee_id
    entry.employee_id = new_employee_id
    entry.source = "Manual"
    _audit(db, "EDIT", user, entry, old, note or f"Changed {role or 'assignment'} employee")
    db.commit()
    return {"message": "Assignment updated.", "entry_id": entry.id, "role": role}


@require_admin
def add_assignment(db, employee_id, process_id, roster_date, user="system", note=""):
    proc = db.get(Process, process_id)
    if not proc:
        raise NotFound("Process", process_id)
    if not db.get(Employee, employee_id):
        raise NotFound("Employee", employee_id)
    _require_draft(db, roster_date)
    _, role, issues = _validated_ctx(db, employee_id, process_id, roster_date)
    if issues:
        raise Conflict("Assignment rejected - it would create a conflict.", _issues_payload(issues))
    entry = RosterEntry(employee_id=employee_id, brand_id=proc.brand_id, process_id=process_id,
                        roster_date=roster_date, status="Assigned", source="Manual")
    db.add(entry)
    db.flush()
    _audit(db, "ADD", user, entry, None, note or f"Added {role} assignment")
    db.commit()
    return {"message": "Assignment added.", "entry_id": entry.id, "role": role}


@require_admin
def remove_assignment(db, entry_id, user="system", note=""):
    entry = db.get(RosterEntry, entry_id)
    if not entry:
        raise NotFound("Roster entry", entry_id)
    _require_draft(db, entry.roster_date)
    _audit(db, "REMOVE", user, entry, None, note or "Assignment removed")
    db.delete(entry)
    db.commit()
    return {"message": "Assignment removed."}


# ---------- publish workflow ----------
@require_admin
def publish_roster(db, year, month, user="system"):
    info = period_info(db, year, month)
    if info["entries"] == 0:
        raise ServiceError("There is no roster to publish for this month - generate it first.", 400)
    p = get_period(db, year, month)
    if p and p.status == "Published":
        raise Conflict("This roster is already published.")
    conflicts = detect_conflicts(db, year, month)
    if conflicts:
        raise Conflict(f"Cannot publish: {len(conflicts)} unresolved conflict(s).",
                       [{"type": c["type"], "employee": c["employee"], "process": c["process"],
                         "date": str(c["date"]), "reason": c["reason"]} for c in conflicts[:50]])
    summ = coverage_summary(coverage_report(db, year, month, explain=False))
    if summ["gaps"] and not get_bool_setting(db, "allow_publish_with_gaps", True):
        raise Conflict(f"Cannot publish: {summ['gaps']} coverage gap(s) remain and publishing with gaps is disabled.")
    if not p:
        p = RosterPeriod(year=year, month=month)
        db.add(p)
    p.status, p.published_at, p.published_by = "Published", _now(), user
    _audit(db, "PUBLISH", user, None, None, f"Published with {summ['gaps']} coverage gap(s)", month_bounds(year, month)[0])
    db.commit()
    return {"message": f"Roster for {year}-{month:02d} published.", "coverage_gaps": summ["gaps"],
            "coverage_pct": summ["coverage_pct"]}


@require_admin
def unpublish_roster(db, year, month, user="system"):
    p = get_period(db, year, month)
    if not p or p.status != "Published":
        raise ServiceError("This roster is not published.", 400)
    p.status, p.published_at, p.published_by = "Draft", None, None
    _audit(db, "UNPUBLISH", user, None, None, "Returned to Draft", month_bounds(year, month)[0])
    db.commit()
    return {"message": f"Roster for {year}-{month:02d} returned to Draft."}
