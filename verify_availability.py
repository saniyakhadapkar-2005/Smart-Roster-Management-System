
from database.db import SessionLocal
from database.models import Employee, Availability

db = SessionLocal()

try:
    print("\n========== AVAILABILITY VERIFICATION ==========")

    employees = db.query(Employee).all()
    records = db.query(Availability).all()

    print("Total Employees:", len(employees))
    print("Total Availability Records:", len(records))

    print("\n========== EMPLOYEE-WISE VERIFICATION ==========")

    for employee in employees:
        availability = db.query(Availability).filter_by(
            employee_id=employee.id
        ).all()

        weekly_offs = [
            record.weekday
            for record in availability
            if not record.is_available
        ]

        print(
            f"{employee.name}: "
            f"{len(availability)} days, "
            f"Weekly Off: {', '.join(weekly_offs)}"
        )

    # Final validation
    valid = len(employees) == 30 and len(records) == 210

    if valid:
        print("\nSUCCESS: All 210 records verified!")
    else:
        print("\nERROR: Record count mismatch!")

except Exception as e:
    print("Verification Error:", e)

finally:
    db.close()
