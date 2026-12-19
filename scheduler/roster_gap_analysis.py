
import calendar
from datetime import date

from database.db import SessionLocal
from database.models import (
    Process,
    Assignment,
    ProcessWorkingRule,
    RosterEntry
)
from scheduler.eligibility import check_employee_eligibility


def analyze_gaps(db, year, month):

    total_gaps = 0
    reason_counts = {}

    last_day = calendar.monthrange(year, month)[1]

    print("\n========== ROSTER GAP ANALYSIS ==========")

    for day in range(1, last_day + 1):

        roster_date = date(year, month, day)
        weekday = roster_date.strftime("%A")

        for process in db.query(Process).order_by(Process.id).all():

            working_rule = db.query(ProcessWorkingRule).filter_by(
                process_id=process.id,
                weekday=weekday
            ).first()

            if not working_rule or not working_rule.is_working_day:
                continue

            required = working_rule.minimum_staff

            assigned_count = db.query(RosterEntry).filter_by(
                process_id=process.id,
                roster_date=roster_date
            ).count()

            if assigned_count >= required:
                continue

            assignments = db.query(Assignment).filter_by(
                process_id=process.id,
                brand_id=process.brand_id
            ).all()

            reasons = []

            for assignment in assignments:

                eligible, reason = check_employee_eligibility(
                    db,
                    assignment.employee_id,
                    process.id,
                    roster_date
                )

                if not eligible:
                    reasons.append(
                        f"Employee {assignment.employee_id}: {reason}"
                    )

            if not reasons:
                reasons.append("No eligible assigned employee found.")

            total_gaps += 1

            for reason in reasons:
                reason_counts[reason] = (
                    reason_counts.get(reason, 0) + 1
                )

            print("\nDate:", roster_date)
            print("Brand ID:", process.brand_id)
            print("Process:", process.name)
            print("Required:", required)
            print("Already Assigned:", assigned_count)

            for reason in reasons:
                print("Reason:", reason)

    print("\n========== FINAL GAP SUMMARY ==========")
    print("Total Coverage Gaps:", total_gaps)

    for reason, count in sorted(
        reason_counts.items(),
        key=lambda item: item[1],
        reverse=True
    ):
        print(f"{reason}: {count}")


if __name__ == "__main__":

    db = SessionLocal()

    try:
        analyze_gaps(db, 2027, 1)

    finally:
        db.close()
