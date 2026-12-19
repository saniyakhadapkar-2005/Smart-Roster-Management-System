"""Employee self-service. These functions take NO employee id: they always use the logged-in employee, so one employee can
never read or change another employee's records."""
import calendar
from datetime import date, timedelta

from database.models import CompOff, LeaveAudit, PublicHoliday, RosterEntry, RosterPeriod
from scheduler.context import month_bounds
from services import crud
from services.auth import require_employee
from services.common import WEEKDAYS


def my_profile(db):
    eid = require_employee()
    emp = crud.get_employee(db, eid)                       # self check passes for the owner
    leaves = [l for l in crud.list_leaves(db) if l["status"] == "Approved"]      # list_leaves is forced to own leaves
    comp = db.query(CompOff).filter_by(employee_id=eid, status="Approved").order_by(CompOff.comp_off_date).all()
    return {**emp, "approved_leaves": leaves,
            "approved_comp_offs": [{"date": c.comp_off_date, "reason": c.reason} for c in comp]}


def my_roster(db, year, month):
    eid = require_employee()
    start, end = month_bounds(year, month)
    entries = {}
    for e in db.query(RosterEntry).filter(RosterEntry.employee_id == eid, RosterEntry.roster_date >= start,
                                          RosterEntry.roster_date <= end).all():
        entries.setdefault(e.roster_date, []).append(e)
    from database.models import Brand, Process
    brands = {b.id: b.name for b in db.query(Brand).all()}
    procs = {p.id: p.name for p in db.query(Process).all()}
    prof = crud.get_employee(db, eid)
    offs = set(prof["weekly_offs"])
    leaves = [l for l in crud.list_leaves(db) if l["status"] == "Approved"]
    comp = {c.comp_off_date for c in db.query(CompOff).filter_by(employee_id=eid, status="Approved").all()}
    hols = {h.holiday_date: h.name for h in db.query(PublicHoliday).filter(
        PublicHoliday.holiday_date >= start, PublicHoliday.holiday_date <= end, PublicHoliday.applies_to_all == True).all()}  # noqa: E712
    period = db.query(RosterPeriod).filter_by(year=year, month=month).first()
    days, d = [], start
    while d <= end:
        if d in entries:
            status = "Working"
            detail = "; ".join(f"{brands.get(x.brand_id)} / {procs.get(x.process_id)}" for x in entries[d])
        elif any(l["start_date"] <= d <= l["end_date"] for l in leaves):
            status, detail = "Approved leave", ""
        elif d in comp:
            status, detail = "Comp-off", ""
        elif d.strftime("%A") in offs:
            status, detail = "Weekly off", ""
        elif d in hols:
            status, detail = "Public holiday", hols[d]
        else:
            status, detail = "Not scheduled", ""
        days.append({"date": d, "weekday": d.strftime("%a"), "status": status, "detail": detail})
        d += timedelta(days=1)
    summary = {k: sum(1 for x in days if x["status"] == k) for k in
               ("Working", "Weekly off", "Approved leave", "Comp-off", "Public holiday", "Not scheduled")}
    return {"period_status": period.status if period else "Not generated", "days": days, "summary": summary}


def my_leaves(db):
    require_employee()
    return crud.list_leaves(db)


def submit_my_leave(db, start_date, end_date, leave_type="Planned Leave"):
    require_employee()
    return crud.create_leave(db, None, start_date, end_date, leave_type)


def my_notifications(db):
    eid = require_employee()
    out = []
    for a in db.query(LeaveAudit).filter(LeaveAudit.employee_id == eid, LeaveAudit.action.in_(("APPROVED", "REJECTED"))
                                         ).order_by(LeaveAudit.id.desc()).limit(20).all():
        l = next((x for x in crud.list_leaves(db) if x["id"] == a.leave_id), None)
        if l:
            out.append({"when": a.performed_at, "message": f"Your leave {l['start_date']} to {l['end_date']} was {a.action.lower()}."})
    for p in db.query(RosterPeriod).filter_by(status="Published").order_by(RosterPeriod.year.desc(), RosterPeriod.month.desc()).limit(3):
        s, e = month_bounds(p.year, p.month)
        if db.query(RosterEntry).filter(RosterEntry.employee_id == eid, RosterEntry.roster_date >= s,
                                        RosterEntry.roster_date <= e).count():
            out.append({"when": p.published_at, "message": f"The roster for {calendar.month_name[p.month]} {p.year} is published."})
    return out
