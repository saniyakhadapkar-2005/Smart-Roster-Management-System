
import calendar
from datetime import date, timedelta

from database.db import SessionLocal
from database.models import (
    Employee,
    Availability,
    Assignment,
    Process,
    ProcessWorkingRule,
    CoverageRule,
    PublicHoliday,
    Leave,
    CompOff,
    RosterEntry
)


# ==========================================
# 1. CHECK PROCESS WORKING STATUS
# ==========================================

def is_process_open(db, process, roster_date):

    weekday = roster_date.strftime("%A")

    working_rule = db.query(ProcessWorkingRule).filter_by(
        process_id=process.id,
        weekday=weekday
    ).first()

    if not working_rule or not working_rule.is_working_day:
        return False, "Process is closed on this weekday."

    holiday = db.query(PublicHoliday).filter(
        PublicHoliday.holiday_date == roster_date,
        (
            (PublicHoliday.applies_to_all == True)
            | (PublicHoliday.brand_id == process.brand_id)
        )
    ).first()

    if holiday:

        coverage_rule = db.query(CoverageRule).filter_by(
            process_id=process.id
        ).first()

        if not coverage_rule or not coverage_rule.works_public_holiday:
            return False, "Process is closed on this public holiday."

    return True, "Process is open."


# ==========================================
# 2. CHECK EMPLOYEE LEAVE AND COMP-OFF
# ==========================================

def check_employee_leave_and_compoff(
    db, employee_id, roster_date
):

    approved_leave = db.query(Leave).filter(
        Leave.employee_id == employee_id,
        Leave.status == "Approved",
        Leave.start_date <= roster_date,
        Leave.end_date >= roster_date
    ).first()

    if approved_leave:
        return False, "Employee is on approved leave."

    approved_compoff = db.query(CompOff).filter_by(
        employee_id=employee_id,
        comp_off_date=roster_date,
        status="Approved"
    ).first()

    if approved_compoff:
        return False, "Employee has approved comp-off."

    return True, "No approved leave or comp-off."


# ==========================================
# 3. GET EMPLOYEE'S ASSIGNED PROCESSES
# ==========================================

def get_employee_processes(db, employee_id):

    assignments = db.query(Assignment).filter_by(
        employee_id=employee_id
    ).all()

    processes = []

    for assignment in assignments:

        process = db.query(Process).filter_by(
            id=assignment.process_id,
            brand_id=assignment.brand_id
        ).first()

        if process:
            processes.append(process)

    return processes


# ==========================================
# 4. CHECK WHETHER EMPLOYEE CAN WORK
#    ON ORIGINAL WEEKLY OFF
# ==========================================

def check_original_off_date(
    db, employee_id, processes, off_date
):

    leave_status, leave_reason = check_employee_leave_and_compoff(
        db, employee_id, off_date
    )

    if not leave_status:
        return False, leave_reason, []

    processes_needing_employee = []

    for process in processes:

        is_open, reason = is_process_open(
            db, process, off_date
        )

        if not is_open:
            continue

        working_rule = db.query(ProcessWorkingRule).filter_by(
            process_id=process.id,
            weekday=off_date.strftime("%A")
        ).first()

        if not working_rule:
            continue

        required = working_rule.minimum_staff

        already_assigned = db.query(RosterEntry).filter_by(
            process_id=process.id,
            roster_date=off_date
        ).count()

        # Employee can work if their addition
        # can satisfy the minimum staffing requirement.
        if already_assigned < required:
            processes_needing_employee.append(process.name)

    if not processes_needing_employee:
        return (
            False,
            "No process requires this employee on this date.",
            []
        )

    return (
        True,
        "Employee can potentially work on original weekly off.",
        processes_needing_employee
    )


# ==========================================
# 5. CHECK WHETHER EMPLOYEE CAN TAKE
#    AN ALTERNATIVE REST DAY
# ==========================================

def check_alternative_rest_date(
    db, employee_id, processes, rest_date
):

    leave_status, leave_reason = check_employee_leave_and_compoff(
        db, employee_id, rest_date
    )

    if not leave_status:
        return False, leave_reason

    open_process_count = 0

    for process in processes:

        is_open, reason = is_process_open(
            db, process, rest_date
        )

        if not is_open:
            continue

        open_process_count += 1

        working_rule = db.query(ProcessWorkingRule).filter_by(
            process_id=process.id,
            weekday=rest_date.strftime("%A")
        ).first()

        if not working_rule:
            continue

        required = working_rule.minimum_staff

        # Count other employees who can cover this process.
        other_staff = db.query(RosterEntry).filter(
            RosterEntry.process_id == process.id,
            RosterEntry.roster_date == rest_date,
            RosterEntry.employee_id != employee_id
        ).count()

        if other_staff < required:

            return False, (
                f"{process.name}: Required {required}, "
                f"other employees assigned {other_staff}."
            )

    if open_process_count == 0:

        return (
            False,
            "No assigned process is open on this date."
        )

    return True, "All assigned processes have sufficient backup coverage."


# ==========================================
# 6. FIND ALTERNATIVE REST DATES
# ==========================================

def get_alternative_dates(off_date, year, month):

    week_start = off_date - timedelta(
        days=off_date.weekday()
    )

    alternative_dates = []

    for i in range(7):

        alternative_date = week_start + timedelta(days=i)

        if (
            alternative_date != off_date
            and alternative_date.year == year
            and alternative_date.month == month
        ):

            alternative_dates.append(alternative_date)

    return alternative_dates


# ==========================================
# 7. GENERATE WEEKLY OFF ADJUSTMENT PLAN
# ==========================================

def find_adjustment_plan(db, year, month):

    total_plans = 0
    unresolved_conflicts = 0
    skipped_dates = 0

    last_day = calendar.monthrange(year, month)[1]

    print("\n==========================================")
    print(" WEEKLY OFF ADJUSTMENT PLANNER")
    print("==========================================")

    print("Month:", calendar.month_name[month], year)
    print("Existing roster entries are read-only.")

    employees = db.query(Employee).order_by(
        Employee.id
    ).all()

    for employee in employees:

        weekly_off = db.query(Availability).filter_by(
            employee_id=employee.id,
            is_available=False
        ).first()

        if not weekly_off:
            continue

        processes = get_employee_processes(
            db, employee.id
        )

        if not processes:
            continue

        for day in range(1, last_day + 1):

            off_date = date(year, month, day)

            if off_date.strftime("%A") != weekly_off.weekday:
                continue

            # ----------------------------------
            # CHECK ORIGINAL WEEKLY OFF
            # ----------------------------------

            can_work, reason, processes_needing = (
                check_original_off_date(
                    db,
                    employee.id,
                    processes,
                    off_date
                )
            )

            if not can_work:

                skipped_dates += 1
                continue

            # ----------------------------------
            # FIND SAFE ALTERNATIVE REST DATE
            # ----------------------------------

            alternative_dates = get_alternative_dates(
                off_date,
                year,
                month
            )

            safe_rest_date = None
            conflict_reasons = []

            for alternative_date in alternative_dates:

                safe, reason = check_alternative_rest_date(
                    db,
                    employee.id,
                    processes,
                    alternative_date
                )

                if safe:

                    safe_rest_date = alternative_date
                    break

                conflict_reasons.append(
                    f"{alternative_date}: {reason}"
                )

            # ----------------------------------
            # DISPLAY EMPLOYEE RESULT
            # ----------------------------------

            print("\n------------------------------------------")
            print("Employee:", employee.name)
            print("Original Weekly Off:", off_date)
            print("Processes needing coverage:", processes_needing)

            if safe_rest_date:

                print("Proposed New Rest Day:", safe_rest_date)
                print("Status: ADJUSTMENT POSSIBLE")

                total_plans += 1

            else:

                print("Proposed New Rest Day: Not found")
                print("Status: CONFLICT - NO SAFE ALTERNATIVE")

                if conflict_reasons:

                    print("Conflict reasons:")

                    for conflict in conflict_reasons:
                        print("-", conflict)

                unresolved_conflicts += 1

    # ======================================
    # 8. FINAL SUMMARY
    # ======================================

    print("\n==========================================")
    print(" FINAL ADJUSTMENT SUMMARY")
    print("==========================================")

    print("Adjustment plans:", total_plans)
    print("Unresolved conflicts:", unresolved_conflicts)
    print("Skipped dates:", skipped_dates)

    print("\nDatabase modified: NO")
    print("Existing roster entries: PRESERVED")


# ==========================================
# 9. MAIN
# ==========================================

if __name__ == "__main__":

    db = SessionLocal()

    try:

        find_adjustment_plan(
            db,
            2027,
            1
        )

    except Exception as error:

        print("\nERROR:", error)

    finally:

        db.close()
