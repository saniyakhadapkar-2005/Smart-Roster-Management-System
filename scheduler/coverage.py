
from scheduler.eligibility import check_employee_eligibility

from database.models import (
    Process,
    Assignment,
    ProcessWorkingRule
)


def check_process_coverage(db, process_id, roster_date):

    # 1. Check process
    process = db.query(Process).filter_by(
        id=process_id
    ).first()

    if not process:
        return {
            "success": False,
            "message": "Process not found."
        }

    # 2. Get working rule for this weekday
    weekday = roster_date.strftime("%A")

    working_rule = db.query(ProcessWorkingRule).filter_by(
        process_id=process_id,
        weekday=weekday
    ).first()

    if not working_rule:
        return {
            "success": False,
            "message": f"Working rule not found for {weekday}."
        }

    # 3. Check whether process is working
    if not working_rule.is_working_day:
        return {
            "success": True,
            "process": process.name,
            "date": str(roster_date),
            "status": "CLOSED",
            "required_staff": 0,
            "available_staff": 0,
            "eligible_employees": [],
            "message": f"{process.name} is closed on {weekday}."
        }

    # 4. Get employees assigned to this process
    assignments = db.query(
        Assignment.employee_id
    ).filter_by(
        process_id=process_id
    ).distinct().all()

    employee_ids = [row[0] for row in assignments]

    # 5. Check employee eligibility
    eligible_employees = []
    unavailable_employees = []

    for employee_id in employee_ids:

        eligible, reason = check_employee_eligibility(
            db=db,
            employee_id=employee_id,
            process_id=process_id,
            roster_date=roster_date
        )

        if eligible:
            eligible_employees.append(employee_id)

        else:
            unavailable_employees.append({
                "employee_id": employee_id,
                "reason": reason
            })

    # 6. Compare available staff with minimum staff
    required_staff = working_rule.minimum_staff
    available_staff = len(eligible_employees)

    if available_staff >= required_staff:
        status = "COVERAGE MET"
        message = "Minimum staffing requirement satisfied."

    else:
        status = "COVERAGE GAP"
        shortage = required_staff - available_staff
        message = f"{shortage} additional employee(s) required."

    # 7. Return result
    return {
        "success": True,
        "process": process.name,
        "date": str(roster_date),
        "status": status,
        "required_staff": required_staff,
        "available_staff": available_staff,
        "eligible_employees": eligible_employees,
        "unavailable_employees": unavailable_employees,
        "message": message
    }


# =====================================
# QUICK TEST
# =====================================

if __name__ == "__main__":

    from datetime import date

    from database.db import SessionLocal

    db = SessionLocal()

    try:

        process = db.query(Process).order_by(
            Process.id
        ).first()

        if process:

            result = check_process_coverage(
                db=db,
                process_id=process.id,
                roster_date=date(2027, 1, 4)
            )

            print("\n========== COVERAGE VALIDATION ==========")

            for key, value in result.items():
                print(f"{key}: {value}")

        else:
            print("No processes found.")

    finally:
        db.close()
