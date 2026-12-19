
from datetime import date

from database.db import SessionLocal
from database.models import Employee, Leave

db = SessionLocal()

# =====================================
# 1. SAMPLE LEAVE DATA
# =====================================

leave_data = [
    {
        "employee_id": 1,
        "start_date": date(2027, 1, 5),
        "end_date": date(2027, 1, 7),
        "leave_type": "Casual",
        "status": "Approved"
    },
    {
        "employee_id": 2,
        "start_date": date(2027, 1, 10),
        "end_date": date(2027, 1, 11),
        "leave_type": "Sick",
        "status": "Approved"
    },
    {
        "employee_id": 3,
        "start_date": date(2027, 2, 15),
        "end_date": date(2027, 2, 17),
        "leave_type": "Earned",
        "status": "Pending"
    },
    {
        "employee_id": 4,
        "start_date": date(2027, 3, 5),
        "end_date": date(2027, 3, 6),
        "leave_type": "Casual",
        "status": "Rejected"
    },
    {
        "employee_id": 5,
        "start_date": date(2027, 3, 20),
        "end_date": date(2027, 3, 22),
        "leave_type": "Sick",
        "status": "Pending"
    }
]


# =====================================
# 2. INSERT LEAVE RECORDS
# =====================================

try:

    print("\n========== PLANNED LEAVE SETUP ==========")

    inserted = 0
    skipped = 0

    for item in leave_data:

        # Validate employee
        employee = db.query(Employee).filter_by(
            id=item["employee_id"]
        ).first()

        if not employee:
            raise ValueError(
                f"Employee not found: {item['employee_id']}"
            )

        # Validate dates
        if item["start_date"] > item["end_date"]:
            raise ValueError(
                "Leave start date cannot be after end date."
            )

        # Validate leave type
        if item["leave_type"] not in [
            "Casual", "Sick", "Earned"
        ]:
            raise ValueError("Invalid leave type.")

        # Validate status
        if item["status"] not in [
            "Pending", "Approved", "Rejected"
        ]:
            raise ValueError("Invalid leave status.")

        # Check overlapping pending or approved leave
        overlapping_leave = db.query(Leave).filter(
            Leave.employee_id == employee.id,
            Leave.status.in_(["Pending", "Approved"]),
            Leave.start_date <= item["end_date"],
            Leave.end_date >= item["start_date"]
        ).first()

        if overlapping_leave:

            # Skip an identical existing record
            same_record = (
                overlapping_leave.start_date == item["start_date"]
                and overlapping_leave.end_date == item["end_date"]
                and overlapping_leave.leave_type == item["leave_type"]
                and overlapping_leave.status == item["status"]
            )

            if same_record:
                print(
                    f"Already exists: Employee {employee.id}"
                )
                skipped += 1
                continue

            raise ValueError(
                f"Overlapping leave found for {employee.name}"
            )

        # Create leave
        leave = Leave(
            employee_id=employee.id,
            start_date=item["start_date"],
            end_date=item["end_date"],
            leave_type=item["leave_type"],
            status=item["status"]
        )

        db.add(leave)
        inserted += 1

        print(
            f"Leave added: {employee.name} - "
            f"{item['leave_type']} - {item['status']}"
        )

    db.commit()

    # =====================================
    # 3. DISPLAY SUMMARY
    # =====================================

    print("\n========== LEAVE SUMMARY ==========")

    print("New Leaves Inserted:", inserted)
    print("Already Existing Leaves Skipped:", skipped)

    print("Total Leave Records:", db.query(Leave).count())

    print("\nPLANNED LEAVE SETUP COMPLETED!")

except Exception as e:

    db.rollback()
    print("\nERROR:", e)

finally:

    db.close()
