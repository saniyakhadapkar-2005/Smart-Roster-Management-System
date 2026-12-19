"""RosterContext: bulk-loads everything the rules need for a date window.

All scheduling rules (generator, conflict detection, coverage, manual-edit
validation) run against this one object, so they can never disagree.
"""
import calendar
from collections import defaultdict
from datetime import date, timedelta

from database.models import (
    AppSetting, Assignment, Availability, BackupAssignment, Brand, CompOff,
    CoverageRule, Employee, Leave, Process, ProcessWorkingRule, PublicHoliday,
    RosterEntry,
)

# machine-readable issue codes
INACTIVE_EMPLOYEE = "INACTIVE_EMPLOYEE"
CLOSED_PROCESS = "CLOSED_PROCESS"
MISMATCH = "ASSIGNMENT_MISMATCH"
WEEKLY_OFF = "WEEKLY_OFF"
LEAVE = "APPROVED_LEAVE"
COMP_OFF = "APPROVED_COMP_OFF"
HOLIDAY = "PUBLIC_HOLIDAY"
REST = "REST_RULE"
CROSS_BRAND = "CROSS_BRAND"
DUPLICATE = "DUPLICATE"

CODE_LABELS = {
    INACTIVE_EMPLOYEE: "Inactive employee",
    CLOSED_PROCESS: "Closed process",
    MISMATCH: "Employee/process mismatch",
    WEEKLY_OFF: "Weekly-off conflict",
    LEAVE: "Approved leave",
    COMP_OFF: "Approved comp-off",
    HOLIDAY: "Public holiday",
    REST: "Rest-rule violation",
    CROSS_BRAND: "Cross-brand double booking",
    DUPLICATE: "Duplicate entry",
}


def month_bounds(year, month):
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def get_setting(db, key, default=None):
    row = db.get(AppSetting, key)
    return row.value if row else default


def get_int_setting(db, key, default):
    try:
        return int(get_setting(db, key, default))
    except (TypeError, ValueError):
        return default


def get_bool_setting(db, key, default=True):
    return str(get_setting(db, key, str(default))).strip().lower() in ("1", "true", "yes", "on")


class RosterContext:
    def __init__(self, db, start, end):
        self.db, self.start, self.end = db, start, end
        self.max_consecutive = get_int_setting(db, "max_consecutive_days", 6)
        pad = timedelta(days=self.max_consecutive + 1)

        self.employees = {e.id: e for e in db.query(Employee).all()}
        self.brands = {b.id: b for b in db.query(Brand).all()}
        self.processes = {p.id: p for p in db.query(Process).order_by(Process.id).all()}

        self.primary = set()
        self.primary_by_proc = defaultdict(list)
        for a in db.query(Assignment).order_by(Assignment.employee_id).all():
            self.primary.add((a.employee_id, a.process_id))
            self.primary_by_proc[a.process_id].append(a.employee_id)

        self.backups = {}  # (emp, proc) -> BackupAssignment
        self.backups_by_proc = defaultdict(list)
        for b in db.query(BackupAssignment).order_by(BackupAssignment.id).all():
            self.backups[(b.employee_id, b.process_id)] = b
            self.backups_by_proc[b.process_id].append(b)

        self.weekly_off = {
            (a.employee_id, a.weekday): (not a.is_available) for a in db.query(Availability).all()
        }
        self.has_availability = {(a.employee_id, a.weekday) for a in db.query(Availability).all()}

        self.leaves = defaultdict(list)
        for l in db.query(Leave).filter(Leave.status == "Approved").all():
            self.leaves[l.employee_id].append((l.start_date, l.end_date, l.leave_type, l.id))
        self.comp_offs = {
            (c.employee_id, c.comp_off_date)
            for c in db.query(CompOff).filter(CompOff.status == "Approved").all()
        }
        self.holidays = defaultdict(list)
        for h in db.query(PublicHoliday).filter(
            PublicHoliday.holiday_date >= start, PublicHoliday.holiday_date <= end
        ).all():
            self.holidays[h.holiday_date].append(h)

        self.coverage = {c.process_id: c for c in db.query(CoverageRule).all()}
        self.rules = {(r.process_id, r.weekday): r for r in db.query(ProcessWorkingRule).all()}

        # roster rows in the window (+padding so rest rules see neighbouring weeks)
        self.entries = {}
        self.by_emp_date = defaultdict(list)
        self.by_proc_date = defaultdict(list)
        self.emp_dates = defaultdict(set)      # employee -> dates with at least one roster entry
        for e in db.query(RosterEntry).filter(
            RosterEntry.roster_date >= start - pad, RosterEntry.roster_date <= end + pad
        ).all():
            self._index(e)

    # ---- in-memory index maintenance (used while generating / simulating) ----
    def _index(self, e):
        self.entries[e.id if e.id is not None else id(e)] = e
        self.by_emp_date[(e.employee_id, e.roster_date)].append(e)
        self.by_proc_date[(e.process_id, e.roster_date)].append(e)
        self.emp_dates[e.employee_id].add(e.roster_date)

    def add_entry(self, e):
        self._index(e)

    def drop_entry(self, e):
        for key in [k for k, v in self.entries.items() if v is e]:
            del self.entries[key]
        self.by_emp_date[(e.employee_id, e.roster_date)].remove(e)
        self.by_proc_date[(e.process_id, e.roster_date)].remove(e)
        if not self.by_emp_date[(e.employee_id, e.roster_date)]:
            self.emp_dates[e.employee_id].discard(e.roster_date)

    # ---- rule helpers ----
    def name(self, emp_id):
        e = self.employees.get(emp_id)
        return e.name if e else f"Employee #{emp_id}"

    def process_state(self, process_id, d):
        """-> (is_open, code, reason)"""
        p = self.processes.get(process_id)
        if not p:
            return False, CLOSED_PROCESS, "Process does not exist."
        brand = self.brands.get(p.brand_id)
        if not p.is_active or (brand and not brand.is_active):
            return False, CLOSED_PROCESS, "Process (or its brand) is closed/inactive."
        wd = d.strftime("%A")
        rule = self.rules.get((process_id, wd))
        if not rule:
            return False, CLOSED_PROCESS, f"No working rule configured for {wd}."
        if not rule.is_working_day:
            return False, CLOSED_PROCESS, f"Process is closed on {wd}."
        hols = [h for h in self.holidays.get(d, []) if h.applies_to_all or h.brand_id == p.brand_id]
        if hols:
            cov = self.coverage.get(process_id)
            if not cov or not cov.works_public_holiday:
                return False, HOLIDAY, f"Process is closed on public holiday '{hols[0].name}'."
        return True, None, "Process is open."

    def required_staff(self, process_id, d):
        rule = self.rules.get((process_id, d.strftime("%A")))
        return rule.minimum_staff if rule else 0

    def role_for(self, emp_id, process_id):
        """-> ('Primary'|'Backup'|None, note)"""
        if (emp_id, process_id) in self.primary:
            return "Primary", None
        b = self.backups.get((emp_id, process_id))
        if b is None:
            return None, "Employee is not assigned to this process (primary or backup)."
        if b.status != "Active":
            return None, (f"Employee is only a backup for this process with status "
                          f"'{b.status}' - only Active backups can be scheduled.")
        return "Backup", None

    def worked_dates(self, emp_id, ignore=()):
        dates = set(self.emp_dates.get(emp_id, ()))
        if ignore:
            ig = {id(x) for x in ignore}
            for x in ignore:
                if x.employee_id == emp_id and all(id(y) in ig for y in self.by_emp_date.get((emp_id, x.roster_date), [])):
                    dates.discard(x.roster_date)
        return dates

    def streak_with(self, emp_id, d, ignore=()):
        worked = self.worked_dates(emp_id, ignore) | {d}
        n, x = 1, d - timedelta(days=1)
        while x in worked:
            n, x = n + 1, x - timedelta(days=1)
        x = d + timedelta(days=1)
        while x in worked:
            n, x = n + 1, x + timedelta(days=1)
        return n

    def other_brand_on(self, emp_id, brand_id, d, ignore=()):
        ig = {id(x) for x in ignore}
        for x in self.by_emp_date.get((emp_id, d), []):
            if id(x) not in ig and x.brand_id != brand_id:
                return x
        return None

    def personal_blockers(self, emp_id, d):
        """Reasons (code, text) the employee cannot work on d regardless of process."""
        out = []
        emp = self.employees.get(emp_id)
        if not emp:
            return [(MISMATCH, "Employee does not exist.")]
        if not emp.is_active:
            out.append((INACTIVE_EMPLOYEE, "Employee is inactive."))
        wd = d.strftime("%A")
        if (emp_id, wd) not in self.has_availability:
            out.append((WEEKLY_OFF, "Employee availability is not configured."))
        elif self.weekly_off.get((emp_id, wd)):
            out.append((WEEKLY_OFF, f"Employee has a weekly off on {wd}."))
        for s, e, t, lid in self.leaves.get(emp_id, []):
            if s <= d <= e:
                out.append((LEAVE, f"Employee is on approved leave #{lid} ({t}: {s} to {e})."))
                break
        if (emp_id, d) in self.comp_offs:
            out.append((COMP_OFF, "Employee has an approved comp-off."))
        return out

    def check_assignment(self, emp_id, process_id, d, ignore=()):
        """Full validation of 'employee works process on date'.

        -> (role, issues) where issues is a list of (code, reason).
        """
        issues = []
        proc = self.processes.get(process_id)
        role, note = self.role_for(emp_id, process_id)
        if role is None:
            issues.append((MISMATCH, note))
        is_open, code, why = self.process_state(process_id, d)
        if not is_open:
            issues.append((code, why))
        issues += self.personal_blockers(emp_id, d)
        if proc:
            other = self.other_brand_on(emp_id, proc.brand_id, d, ignore)
            if other:
                ob = self.brands.get(other.brand_id)
                issues.append((CROSS_BRAND, f"Employee is already assigned to brand "
                                            f"'{ob.name if ob else other.brand_id}' on {d}."))
        streak = self.streak_with(emp_id, d, ignore)
        if streak > self.max_consecutive:
            issues.append((REST, f"Would be working {streak} consecutive days "
                                 f"(maximum allowed: {self.max_consecutive})."))
        return role, issues
