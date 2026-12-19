from datetime import date, timedelta


def date_with_weekday(year, month, weekday_name):
    d = date(year, month, 1)
    while d.strftime("%A") != weekday_name:
        d += timedelta(days=1)
    return d


def ordinary_day(year, month, skip_weekdays=("Sunday",)):
    d = date(year, month, 8)
    while d.strftime("%A") in skip_weekdays:
        d += timedelta(days=1)
    return d


def free_employees(db):
    from services import crud
    return [e["id"] for e in crud.list_employees(db) if not e["primary"]]


def usable_for(db, emp_id, process_id, d):
    """True when emp would pass every rule on d except being assigned to the process."""
    from scheduler.context import RosterContext
    ctx = RosterContext(db, d, d)
    return not [c for c, _ in ctx.check_assignment(emp_id, process_id, d)[1] if c != "ASSIGNMENT_MISMATCH"]


def gap_with_available_backup(db, year, month):
    """A coverage gap + an unassigned employee who could legitimately back it up on that date."""
    from scheduler.validation import coverage_report
    for gap in coverage_report(db, year, month, explain=False):
        if gap["status"] != "Gap":
            continue
        for emp in free_employees(db):
            if usable_for(db, emp, gap["process_id"], gap["date"]):
                return gap, emp
    raise AssertionError("no gap with an available backup found")
