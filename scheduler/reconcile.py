"""Roster reconciliation: bring a Draft roster back in line with the current master data.

Why this exists: whenever data changes AFTER a roster was generated (a leave/comp-off is approved, a holiday or weekly off
is added, an employee/process is deactivated, the rest rule is tightened) stored roster entries can become invalid. Nothing
used to re-validate them, so conflicts appeared. Reconciliation fixes the cause instead of hiding the symptom:

  for every invalid entry -> replace the employee with a genuinely eligible one (primary, then Active backup, then
  Active emergency reserve); if nobody is eligible the entry is removed and the day becomes an honest, explained gap.

Published months are never modified (they only report what needs attention). Every change is written to the audit log.
"""
from datetime import date

from database.models import RosterAudit, RosterEntry, RosterPeriod
from scheduler.context import RosterContext, get_bool_setting, month_bounds
from scheduler.validation import detect_conflicts
from services.auth import actor_name, require_admin


def _months(start, end):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _pick_replacement(ctx, process_id, d, use_backups, use_reserve, exclude):
    month_load = lambda emp: len([x for x in ctx.emp_dates.get(emp, ()) if x.year == d.year and x.month == d.month])  # noqa: E731
    pools = [([e for e in ctx.primary_by_proc.get(process_id, [])], "Primary")]
    if use_backups:
        active = [b for b in ctx.backups_by_proc.get(process_id, []) if b.status == "Active"]
        pools.append(([b.employee_id for b in active if not b.is_emergency_reserve], "Backup"))
        if use_reserve:
            pools.append(([b.employee_id for b in active if b.is_emergency_reserve], "Backup"))
    for pool, source in pools:
        ok = []
        for emp in pool:
            if emp == exclude or any(x.process_id == process_id for x in ctx.by_emp_date.get((emp, d), [])):
                continue
            if not ctx.check_assignment(emp, process_id, d)[1]:
                ok.append(emp)
        if ok:
            return min(ok, key=lambda i: (month_load(i), i)), source
    return None


def _reconcile(db, year, month, user, reason=""):
    start, end = month_bounds(year, month)
    ctx = RosterContext(db, start, end)
    use_backups = get_bool_setting(db, "use_backups_in_generation", True)
    use_reserve = get_bool_setting(db, "use_emergency_reserve", True)
    conflicts = detect_conflicts(db, year, month, ctx=ctx)
    ids = sorted({c["entry_id"] for c in conflicts if c["entry_id"]},
                 key=lambda i: (ctx.entries[i].roster_date, i))
    replaced = removed = 0
    for eid in ids:
        e = ctx.entries.get(eid)
        if e is None:
            continue
        d = e.roster_date
        issues = ctx.check_assignment(e.employee_id, e.process_id, d, ignore=(e,))[1]
        if not issues:                      # an earlier fix already resolved it (e.g. a rest-rule run)
            continue
        why = "; ".join(r for _, r in issues)
        old = e.employee_id
        old_name = ctx.name(old)
        ctx.drop_entry(e)
        pick = _pick_replacement(ctx, e.process_id, d, use_backups, use_reserve, exclude=old)
        if pick:
            new, src = pick
            e.employee_id, e.source = new, src
            e.brand_id = ctx.processes[e.process_id].brand_id
            ctx.add_entry(e)
            replaced += 1
            db.add(RosterAudit(action="RECONCILE", roster_date=d, entry_id=e.id, employee_id=new, old_employee_id=old,
                               brand_id=e.brand_id, process_id=e.process_id, performed_by=user,
                               details=f"Replaced {old_name} with {ctx.name(new)} ({src}). Rule broken: {why}"
                                       + (f" [{reason}]" if reason else "")))
        else:
            removed += 1
            db.add(RosterAudit(action="RECONCILE", roster_date=d, entry_id=e.id, employee_id=None, old_employee_id=old,
                               brand_id=e.brand_id, process_id=e.process_id, performed_by=user,
                               details=f"Removed {old_name}: no eligible replacement. Rule broken: {why}"
                                       + (f" [{reason}]" if reason else "")))
            db.delete(e)
    remaining = len(detect_conflicts(db, year, month, ctx=ctx))
    if replaced or removed:
        db.add(RosterAudit(action="RECONCILE", roster_date=start, performed_by=user,
                           details=f"{replaced} replaced, {removed} removed, {remaining} conflicts remain"
                                   + (f" [{reason}]" if reason else "")))
    db.commit()
    return {"replaced": replaced, "removed": removed, "remaining_conflicts": remaining, "examined": len(ids)}


@require_admin
def reconcile_month(db, year, month, user=None, reason="manual"):
    user = user or actor_name()
    p = db.query(RosterPeriod).filter_by(year=year, month=month).first()
    if p and p.status == "Published":
        return {"success": False, "replaced": 0, "removed": 0, "remaining_conflicts": None,
                "message": f"{year}-{month:02d} is Published and locked. Unpublish it first to resolve conflicts."}
    res = _reconcile(db, year, month, user, reason)
    res["success"] = True
    res["message"] = (f"Checked {res['examined']} conflicting entries: {res['replaced']} replaced with eligible staff, "
                      f"{res['removed']} removed (no eligible replacement - now explained gaps); "
                      f"{res['remaining_conflicts']} conflicts remain.")
    return res


def reconcile_range(db, start, end, reason=""):
    """Called after a leave/comp-off approval. Returns a short note for the UI/API message (or '')."""
    notes = []
    for y, m in _months(start, end):
        s, e = month_bounds(y, m)
        if db.query(RosterEntry).filter(RosterEntry.roster_date >= s, RosterEntry.roster_date <= e).count() == 0:
            continue
        p = db.query(RosterPeriod).filter_by(year=y, month=m).first()
        if p and p.status == "Published":
            n = len(detect_conflicts(db, y, m))
            if n:
                notes.append(f"Warning: the roster for {y}-{m:02d} is Published (locked) and now has {n} conflict(s); "
                             "unpublish and reconcile it.")
            continue
        res = _reconcile(db, y, m, actor_name(), reason)
        if res["replaced"] or res["removed"]:
            notes.append(f"Roster {y}-{m:02d} adjusted automatically: {res['replaced']} assignment(s) replaced, "
                         f"{res['removed']} removed (see Audit history).")
    return " ".join(notes)
