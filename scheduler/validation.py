"""Conflict detection, coverage/gap analysis, backup recommendations (read-only; never writes)."""
from collections import Counter, defaultdict
from datetime import timedelta

from scheduler import context as C
from scheduler.context import RosterContext, month_bounds
from services.auth import require_admin


# ---------------------------------------------------------------- conflicts
def _root_cause(ctx, e, code, reason):
    """Plain-language explanation of WHY this stored entry violates a rule."""
    d = e.roster_date
    if code == C.LEAVE:
        return ("The entry was created/kept without re-checking after this leave was approved - the roster is stale "
                "relative to the leave record.")
    if code == C.COMP_OFF:
        return "The entry was created/kept without re-checking after the comp-off was approved - the roster is stale."
    if code == C.WEEKLY_OFF:
        return ("The employee's weekly-off setting (Availability) now includes this weekday, but the roster entry was "
                "created before/without that rule.")
    if code == C.HOLIDAY:
        names = ", ".join(h.name for h in ctx.holidays.get(d, []))
        return (f"A public holiday ({names}) applies and the process is not configured to work on holidays; "
                "the holiday was added after the roster was generated, or the process rule changed.")
    if code == C.CLOSED_PROCESS:
        return "The process/brand was closed or its working-day rule changed after the entry was created."
    if code == C.INACTIVE_EMPLOYEE:
        return "The employee was deactivated after the roster was generated."
    if code == C.MISMATCH:
        return ("The employee is not a primary resource (or not an Active backup) for this process - the assignment "
                "was removed/changed after generation or was entered incorrectly.")
    if code == C.REST:
        return (f"The employee would work more than {ctx.max_consecutive} consecutive days "
                "(Settings > max consecutive working days).")
    if code == C.CROSS_BRAND:
        return "The same employee is rostered on two different brands on the same date."
    if code == C.DUPLICATE:
        return "Duplicate roster row."
    return reason


def _entry_row(ctx, e, code, reason):
    emp, br, pr = ctx.employees.get(e.employee_id), ctx.brands.get(e.brand_id), ctx.processes.get(e.process_id)
    return {
        "type": C.CODE_LABELS.get(code, code), "code": code, "entry_id": e.id,
        "employee_id": e.employee_id, "employee": emp.name if emp else f"#{e.employee_id}",
        "brand_id": e.brand_id, "brand": br.name if br else f"#{e.brand_id}",
        "process_id": e.process_id, "process": pr.name if pr else f"#{e.process_id}",
        "date": e.roster_date, "reason": reason, "root_cause": _root_cause(ctx, e, code, reason),
        "entry_source": e.source,
    }


@require_admin
def detect_conflicts(db, year, month, ctx=None):
    """Every rule violation among the saved roster entries of a month."""
    start, end = month_bounds(year, month)
    ctx = ctx or RosterContext(db, start, end)
    entries = sorted(
        [e for e in ctx.entries.values() if start <= e.roster_date <= end],
        key=lambda e: (e.roster_date, e.employee_id, e.process_id),
    )
    rows, seen = [], Counter()
    for e in entries:
        seen[(e.employee_id, e.process_id, e.roster_date)] += 1
        if seen[(e.employee_id, e.process_id, e.roster_date)] > 1:
            rows.append(_entry_row(ctx, e, C.DUPLICATE, "Same employee, process and date appear more than once."))
        proc = ctx.processes.get(e.process_id)
        if proc is None or proc.brand_id != e.brand_id:
            rows.append(_entry_row(ctx, e, C.MISMATCH, "Entry brand does not match the process's brand."))
        role, issues = ctx.check_assignment(e.employee_id, e.process_id, e.roster_date, ignore=(e,))
        for code, reason in issues:
            rows.append(_entry_row(ctx, e, code, reason))
    return rows


# ---------------------------------------------------------------- gaps
def _primary_label(codes):
    """Most meaningful reason label(s): rest-rule is only secondary when something else already blocks the person."""
    main = [c for c in codes if c != C.REST] or list(codes)
    return sorted({C.CODE_LABELS.get(c, c).lower() for c in main})


def explain_gap(ctx, process_id, d):
    """Full explanation of a gap: required staff, who is eligible/available/unavailable, backup status."""
    required = ctx.required_staff(process_id, d)
    unavailable, available, eligible_names = [], [], []
    code_union = set()
    primaries = ctx.primary_by_proc.get(process_id, [])
    for emp_id in primaries:
        eligible_names.append(ctx.name(emp_id))
        if any(x.process_id == process_id for x in ctx.by_emp_date.get((emp_id, d), [])):
            continue                                    # already working this process
        role, issues = ctx.check_assignment(emp_id, process_id, d)
        if issues:
            codes = [c for c, _ in issues]
            code_union.update(c for c in codes if c != C.REST or len(codes) == 1)
            unavailable.append({"employee_id": emp_id, "employee": ctx.name(emp_id), "role": "Primary",
                                "reason": "; ".join(r for _, r in issues), "codes": codes})
        else:
            available.append(ctx.name(emp_id))
    options, unusable, active_backups = [], [], 0
    for b in ctx.backups_by_proc.get(process_id, []):
        row = {"employee_id": b.employee_id, "employee": ctx.name(b.employee_id),
               "emergency_reserve": b.is_emergency_reserve, "status": b.status}
        if b.status != "Active":
            unusable.append({**row, "reason": f"Backup status is '{b.status}' (must be Active)."})
            continue
        active_backups += 1
        eligible_names.append(f"{ctx.name(b.employee_id)} (backup)")
        role, issues = ctx.check_assignment(b.employee_id, process_id, d)
        if issues:
            unusable.append({**row, "reason": "; ".join(r for _, r in issues)})
        else:
            options.append(row)
            available.append(f"{ctx.name(b.employee_id)} (backup)")
    all_bk = ctx.backups_by_proc.get(process_id, [])
    if not all_bk:
        backup_summary = "No backup resource is defined for this process."
    elif not active_backups:
        st = Counter(b.status for b in all_bk)
        backup_summary = "Backups exist but none is Active (" + ", ".join(f"{n} {s}" for s, n in st.items()) + ")."
    elif not options:
        backup_summary = "Active backup(s) exist but all are unavailable on this date."
    else:
        backup_summary = "An eligible Active backup is available."
    if not primaries:
        category = "No primary employee is assigned to this process"
    elif unavailable and len(unavailable) == len([p for p in primaries
                                                  if not any(x.process_id == process_id for x in ctx.by_emp_date.get((p, d), []))]):
        who = "The only assigned employee is" if len(primaries) == 1 else f"All {len(primaries)} assigned employees are"
        category = f"{who} unavailable: " + ", ".join(_primary_label(code_union))
    else:
        category = "Staffing shortfall"
    return {
        "required": required, "eligible_employees": eligible_names, "available_employees": available,
        "unavailable": unavailable, "backup_options": options, "unusable_backups": unusable,
        "trained_backup_exists": active_backups > 0, "backup_summary": backup_summary,
        "reason_category": category, "root_cause": f"{category}. {backup_summary}",
    }


@require_admin
def coverage_report(db, year, month, ctx=None, explain=True):
    """One row per open process-day: required vs assigned, with gap explanations."""
    start, end = month_bounds(year, month)
    ctx = ctx or RosterContext(db, start, end)
    rows = []
    d = start
    while d <= end:
        for pid, proc in ctx.processes.items():
            is_open, _, why = ctx.process_state(pid, d)
            if not is_open:
                continue
            required = ctx.required_staff(pid, d)
            staff = sorted({x.employee_id for x in ctx.by_proc_date.get((pid, d), [])})
            row = {
                "date": d, "brand_id": proc.brand_id, "brand": ctx.brands[proc.brand_id].name,
                "process_id": pid, "process": proc.name, "required": required, "assigned": len(staff),
                "status": "Covered" if len(staff) >= required else "Gap",
                "assigned_employees": ", ".join(ctx.name(i) for i in staff),
            }
            if row["status"] == "Gap" and explain:
                ex = explain_gap(ctx, pid, d)
                row["shortfall"] = required - len(staff)
                row.update(ex)
                row["explanation"] = (
                    "; ".join(f"{u['employee']}: {u['reason']}" for u in ex["unavailable"])
                    or "No primary employee is assigned to this process."
                )
            rows.append(row)
        d += timedelta(days=1)
    return rows


def coverage_summary(rows):
    total = len(rows)
    gaps = [r for r in rows if r["status"] == "Gap"]
    return {"process_days": total, "gaps": len(gaps),
            "coverage_pct": round(100 * (total - len(gaps)) / total, 1) if total else 100.0}


# ---------------------------------------------------------------- dry-run validation & alternatives
@require_admin
def validate_assignment(db, employee_id, process_id, roster_date, ignore_entry_id=None):
    """Dry-run validation used by manual edits and the UI."""
    ctx = RosterContext(db, roster_date, roster_date)
    ignore = [ctx.entries[ignore_entry_id]] if ignore_entry_id in ctx.entries else []
    role, issues = ctx.check_assignment(employee_id, process_id, roster_date, ignore=ignore)
    return {"valid": not issues, "role": role,
            "issues": [{"code": c, "type": C.CODE_LABELS.get(c, c), "reason": r} for c, r in issues]}


@require_admin
def suggest_alternatives(db, process_id, roster_date, exclude_employee_id=None, ctx=None):
    """Employees who could validly work this process on this date (primaries first, then Active backups)."""
    ctx = ctx or RosterContext(db, roster_date, roster_date)
    out = []
    candidates = [(e, "Primary") for e in ctx.primary_by_proc.get(process_id, [])] + \
                 [(b.employee_id, "Backup (reserve)" if b.is_emergency_reserve else "Backup")
                  for b in ctx.backups_by_proc.get(process_id, [])]
    for emp_id, kind in candidates:
        if emp_id == exclude_employee_id:
            continue
        if any(x.process_id == process_id for x in ctx.by_emp_date.get((emp_id, roster_date), [])):
            continue
        role, issues = ctx.check_assignment(emp_id, process_id, roster_date)
        if not issues:
            out.append({"employee_id": emp_id, "employee": ctx.name(emp_id), "role": kind})
    return out


# ---------------------------------------------------------------- backup recommendations
@require_admin
def backup_recommendations(db, year, month, top=3):
    """Which unassigned employees could genuinely cover the gaps of each process.

    RECOMMENDATIONS ONLY: nothing is created. An admin must add the person as a backup (starts as Pending Training)
    and activate them after training.
    """
    start, end = month_bounds(year, month)
    ctx = RosterContext(db, start, end)
    gaps = [r for r in coverage_report(db, year, month, ctx=ctx, explain=False) if r["status"] == "Gap"]
    by_proc = defaultdict(list)
    for g in gaps:
        by_proc[g["process_id"]].append(g["date"])
    out = []
    for pid, dates in by_proc.items():
        proc = ctx.processes[pid]
        rows = []
        for emp in ctx.employees.values():
            if not emp.is_active or (emp.id, pid) in ctx.primary or (emp.id, pid) in ctx.backups:
                continue
            n = 0
            for d in dates:
                _, issues = ctx.check_assignment(emp.id, pid, d)
                if not [c for c, _ in issues if c != C.MISMATCH]:
                    n += 1
            if n:
                rows.append({"process_id": pid, "brand": ctx.brands[proc.brand_id].name, "process": proc.name,
                             "employee_id": emp.id, "employee": emp.name, "gap_days_coverable": n,
                             "total_gap_days": len(dates), "has_primary_role_elsewhere": any(e == emp.id for e, _ in ctx.primary)})
        rows.sort(key=lambda r: (-r["gap_days_coverable"], r["has_primary_role_elsewhere"], r["employee_id"]))
        out += rows[:top]
    return sorted(out, key=lambda r: (r["brand"], r["process"], -r["gap_days_coverable"]))
