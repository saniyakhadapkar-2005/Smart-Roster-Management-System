
from datetime import date

from database.db import SessionLocal
from database.models import Employee, CompOff

db = SessionLocal()

# =====================================
# 1. SAMPLE COMP-OFF DATA
# =====================================

comp_off_data = [
    {
        "employee_id": 6,
        "earned_on": date(2027, 1, 26),
        "comp_off_date": date(2027, 1, 28),
        "reason": "Worked on Republic Day",
        "status": "Approved"
    },
    {
        "employee_id": 7,
        "earned_on": date(2027, 2, 7),
        "comp_off_date": date(2027, 2, 9),
        "reason": "Worked on weekly off",
        "status": "Pending"
    },
    {
        "employee_id": 8,
        "earned_on": date(2027, 3, 10),
        "comp_off_date": date(2027, 3, 12),
        "reason": "Additional operational support",
        "status": "Approved"
    },
    {
        "employee_id": 9,
        "earned_on": date(2027, 4, 4),
        "comp_off_date": date(2027, 4, 6),
        "reason": "Worked on Sunday",
        "status": "Rejected"
    }
]


# =====================================
# 2. INSERT COMP-OFF RECORDS
# =====================================

try:

    print("\n========== COMP-OFF SETUP ==========")

    inserted = 0
    skipped = 0

    for item in comp_off_data:

        employee = db.query(Employee).filter_by(
            id=item["employee_id"]
        ).first()

        if not employee:
            raise ValueError(
                f"Employee not found: {item['employee_id']}"
            )

        if item["earned_on"] >= item["comp_off_date"]:
            # A future or same-day comp-off is not allowed
            # in this sample workflow.
            raise ValueError(
                "Comp-off date must be after earned date."
            )

        if item["status"] not in [
            "Pending", "Approved", "Rejected"
        ]:
            raise ValueError("Invalid comp-off status.")

        existing = db.query(CompOff).filter_by(
            employee_id=employee.id,
            earned_on=item["earned_on"],
            comp_off_date=item["comp_off_date"]
        ).first()

        if existing:

            existing.reason = item["reason"]
            existing.status = item["status"]

            print(f"Updated: {employee.name}")
            skipped += 1

        else:

            record = CompOff(
                employee_id=employee.id,
                earned_on=item["earned_on"],
                comp_off_date=item["comp_off_date"],
                reason=item["reason"],
                status=item["status"]
            )

            db.add(record)
            inserted += 1

            print(f"Inserted: {employee.name}")

    db.commit()

    print("\n========== COMP-OFF SUMMARY ==========")

    print("New Records:", inserted)
    print("Existing Records Updated:", skipped)
    print("Total Comp-Off Records:", db.query(CompOff).count())

    print("\nCOMP-OFF SETUP COMPLETED!")

except Exception as e:

    db.rollback()
    print("\nERROR:", e)

finally:

    db.close()
