"""Monthly roster generation.

Safety rules
* A Published month is never touched.
* ``mode="fill"`` (default) only ADDS missing coverage - existing entries are
  kept, so running it twice can never create duplicates.
* ``mode="regenerate"`` removes only auto-generated entries of a Draft month
  (Manual edits are kept), needs ``confirm_regenerate=True`` and takes a DB
  snapshot first.
* Only eligible employees are used; Active backups only after primaries, then
  emergency reserves. Anything still uncovered is reported as a gap.
"""
from collections import defaultdict
from datetime import timedelta

from database.migrate import snapshot_db
from database.models import RosterAudit, RosterEntry, RosterPeriod, _now
from scheduler.context import (
    RosterContext, get_bool_setting, month_bounds,
)
from scheduler.validation import coverage_report, coverage_summary
from services.auth import require_admin


def _result(success, message, **extra):
    base = {"success": success, "message": message, "generated": 0, "removed": 0,
            "gaps": [], "coverage_pct": None, "period_status": None}
    base.update(extra)
    return base


@require_admin
def generate_monthly_roster(db, year, month, mode="fill", confirm_regenerate=False,
                            user="system", use_backups=None):
    if mode not in ("fill", "regenerate"):
        return _result(False, "mode must be 'fill' or 'regenerate'.")
    start, end = month_bounds(year, month)
    period = db.query(RosterPeriod).filter_by(year=year, month=month).first()
    if period and period.status == "Published":
        return _result(False, f"Roster for {year}-{month:02d} is Published and will not be changed. "
                              "Unpublish it first if you really need to regenerate.",
                       period_status="Published")
    if mode == "regenerate" and not confirm_regenerate:
        return _result(False, "Regeneration removes auto-generated entries of this month. "
                              "Pass confirm_regenerate=True to proceed.")
    use_backups = get_bool_setting(db, "use_backups_in_generation", True) if use_backups is None else use_backups
    use_reserve = get_bool_setting(db, "use_emergency_reserve", True)

    try:
        removed = 0
        if mode == "regenerate":
            snapshot_db(f"pre_regenerate_{year}{month:02d}")
            doomed = db.query(RosterEntry).filter(
                RosterEntry.roster_date >= start, RosterEntry.roster_date <= end,
                RosterEntry.source.in_(("Primary", "Backup"))).all()
            removed = len(doomed)
            for e in doomed:
                db.delete(e)
            db.flush()

        ctx = RosterContext(db, start, end)
        load = defaultdict(set)
        for e in ctx.entries.values():
            if start <= e.roster_date <= end:
                load[e.employee_id].add(e.roster_date)

        def pick(candidates, process_id, d, need):
            ok = []
            for emp_id in candidates:
                if any(x.process_id == process_id for x in ctx.by_emp_date.get((emp_id, d), [])):
                    continue
                _, issues = ctx.check_assignment(emp_id, process_id, d)
                if not issues:
                    ok.append(emp_id)
            ok.sort(key=lambda i: (len(load[i]), i))
            return ok[:need]

        generated = 0
        d = start
        while d <= end:
            for pid, proc in ctx.processes.items():
                if not ctx.process_state(pid, d)[0]:
                    continue
                have = {x.employee_id for x in ctx.by_proc_date.get((pid, d), [])}
                need = ctx.required_staff(pid, d) - len(have)
                if need <= 0:
                    continue
                chosen = [(i, "Primary") for i in pick(ctx.primary_by_proc.get(pid, []), pid, d, need)]
                if len(chosen) < need and use_backups:
                    active = [b for b in ctx.backups_by_proc.get(pid, []) if b.status == "Active"]
                    for reserve in (False, True):
                        if reserve and not use_reserve:
                            break
                        pool = [b.employee_id for b in active if b.is_emergency_reserve == reserve]
                        chosen += [(i, "Backup") for i in pick(pool, pid, d, need - len(chosen))]
                        if len(chosen) >= need:
                            break
                for emp_id, src in chosen:
                    entry = RosterEntry(employee_id=emp_id, brand_id=proc.brand_id, process_id=pid,
                                        roster_date=d, status="Assigned", source=src)
                    db.add(entry)
                    ctx.add_entry(entry)
                    load[emp_id].add(d)
                    generated += 1
            d += timedelta(days=1)

        if not period:
            period = RosterPeriod(year=year, month=month, status="Draft")
            db.add(period)
        period.generated_at = _now()
        cov = coverage_report(db, year, month, ctx=ctx)
        summ = coverage_summary(cov)
        db.add(RosterAudit(
            action="REGENERATE" if mode == "regenerate" else "GENERATE", roster_date=start,
            performed_by=user,
            details=f"{mode}: +{generated} entries, -{removed} removed, {summ['gaps']} unresolved gaps, "
                    f"coverage {summ['coverage_pct']}%"))
        db.commit()
        gaps = [r for r in cov if r["status"] == "Gap"]
        return _result(True, f"Roster for {year}-{month:02d} generated as Draft: {generated} entries added"
                             f"{f', {removed} replaced' if removed else ''}, {len(gaps)} coverage gaps remain.",
                       generated=generated, removed=removed, gaps=gaps,
                       coverage_pct=summ["coverage_pct"], period_status=period.status)
    except Exception as exc:  # never leave a half-written roster
        db.rollback()
        return _result(False, f"Generation failed and was rolled back: {exc}")


if __name__ == "__main__":
    import sys
    from database.db import SessionLocal
    y, m = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (2027, 1)
    s = SessionLocal()
    try:
        r = generate_monthly_roster(s, y, m)
        print(r["message"], "| coverage:", r["coverage_pct"], "%")
    finally:
        s.close()
