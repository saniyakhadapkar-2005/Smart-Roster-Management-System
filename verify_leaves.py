from database.db import SessionLocal
from database.models import Leave, Employee

db = SessionLocal()

try:
    print("\n========== LEAVE VERIFICATION ==========")

    leaves = db.query(Leave).order_by(Leave.id).all()

    print("Total Leave Records:", len(leaves))

    for leave in leaves:

        employee = db.query(Employee).filter_by(
            id=leave.employee_id
        ).first()

        print(
            f"{employee.name} | "
            f"{leave.start_date} to {leave.end_date} | "
            f"{leave.leave_type} | {leave.status}"
        )

    print("\nLeave verification completed!")

finally:
    db.close()