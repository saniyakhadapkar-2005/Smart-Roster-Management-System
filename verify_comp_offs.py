
from database.db import SessionLocal
from database.models import CompOff, Employee

db = SessionLocal()

try:

    print("\n========== COMP-OFF VERIFICATION ==========")

    records = db.query(CompOff).order_by(CompOff.id).all()

    print("Total Comp-Off Records:", len(records))

    for record in records:

        employee = db.query(Employee).filter_by(
            id=record.employee_id
        ).first()

        print(
            f"{employee.name} | "
            f"Earned On: {record.earned_on} | "
            f"Comp-Off: {record.comp_off_date} | "
            f"Reason: {record.reason} | "
            f"Status: {record.status}"
        )

    print("\nComp-Off verification completed!")

finally:

    db.close()
