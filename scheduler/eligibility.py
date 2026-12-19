
from database.models import (
    Employee,
    Process,
    Assignment,
    Availability,
    Leave,
    PublicHoliday,
    CompOff,
    CoverageRule,
    ProcessWorkingRule
)


def check_employee_eligibility(db, employee_id, process_id, roster_date):

    # 1. Check employee
    employee = db.query(Employee).filter_by(
        id=employee_id
    ).first()

    if not employee:
        return False, "Employee does not exist."

    # 2. Check process
    process = db.query(Process).filter_by(
        id=process_id
    ).first()

    if not process:
        return False, "Process does not exist."

    # 3. Check employee assignment
    assignment = db.query(Assignment).filter_by(
        employee_id=employee_id,
        process_id=process_id
    ).first()

    if not assignment:
        return False, "Employee is not assigned to this process."

    # 4. Check process working day
    weekday = roster_date.strftime("%A")

    working_rule = db.query(ProcessWorkingRule).filter_by(
        process_id=process_id,
        weekday=weekday
    ).first()

    if not working_rule:
        return False, f"Working rule missing for {weekday}."

    if not working_rule.is_working_day:
        return False, f"Process is closed on {weekday}."

    # 5. Check public holiday
    holidays = db.query(PublicHoliday).filter_by(
        holiday_date=roster_date
    ).all()

    matching_holiday = any(
        holiday.applies_to_all
        or holiday.brand_id == process.brand_id
        for holiday in holidays
    )

    coverage = db.query(CoverageRule).filter_by(
        process_id=process_id
    ).first()

    if not coverage:
        return False, "Coverage rule missing."

    if matching_holiday and not coverage.works_public_holiday:
        return False, "Process is closed on this public holiday."

    # 6. Check employee weekly availability
    availability = db.query(Availability).filter_by(
        employee_id=employee_id,
        weekday=weekday
    ).first()

    if not availability:
        return False, "Employee availability is not configured."

    if not availability.is_available:
        return False, f"Employee has weekly off on {weekday}."

    # 7. Check approved leave
    approved_leave = db.query(Leave).filter(
        Leave.employee_id == employee_id,
        Leave.status == "Approved",
        Leave.start_date <= roster_date,
        Leave.end_date >= roster_date
    ).first()

    if approved_leave:
        return False, "Employee is on approved leave."

    # 8. Check approved comp-off
    approved_comp_off = db.query(CompOff).filter_by(
        employee_id=employee_id,
        comp_off_date=roster_date,
        status="Approved"
    ).first()

    if approved_comp_off:
        return False, "Employee has approved comp-off."

    return True, "Employee is eligible for this process."


# =====================================
# QUICK TEST (NO EXTRA TEST FILE)
# =====================================

if __name__ == "__main__":

    from datetime import date
    from database.db import SessionLocal

    db = SessionLocal()

    try:

        assignment = db.query(Assignment).order_by(
            Assignment.id
        ).first()

        if assignment:

            result, reason = check_employee_eligibility(
                db=db,
                employee_id=assignment.employee_id,
                process_id=assignment.process_id,
                roster_date=date(2027, 1, 4)
            )

            print("\n========== ELIGIBILITY CHECK ==========")
            print("Employee ID:", assignment.employee_id)
            print("Process ID:", assignment.process_id)
            print("Date:", date(2027, 1, 4))
            print("Eligible:", result)
            print("Reason:", reason)

        else:
            print("No assignments found.")

    finally:
        db.close()
