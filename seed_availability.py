
from database.db import SessionLocal
from database.models import Employee, Availability

# Database connection
db = SessionLocal()

# All 7 weekdays
weekdays = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday"
]

try:
    print("\n========== WEEKLY AVAILABILITY SETUP ==========")

    # 1. Fetch all employees
    employees = db.query(Employee).order_by(Employee.id).all()

    if not employees:
        print("No employees found. Run seed_data.py first.")
    else:
        inserted = 0
        updated = 0

        # 2. Create availability for each employee
        for employee in employees:

            # Distribute weekly offs across 7 days
            weekly_off = weekdays[(employee.id - 1) % 7]

            for weekday in weekdays:

                # Employee is unavailable on weekly off
                is_available = weekday != weekly_off

                # Check existing record
                record = db.query(Availability).filter_by(
                    employee_id=employee.id,
                    weekday=weekday
                ).first()

                if record:
                    record.is_available = is_available
                    updated += 1

                else:
                    record = Availability(
                        employee_id=employee.id,
                        weekday=weekday,
                        is_available=is_available
                    )

                    db.add(record)
                    inserted += 1

        # 3. Save records
        db.commit()

        # 4. Display summary
        total = db.query(Availability).count()

        weekly_off_count = db.query(Availability).filter_by(
            is_available=False
        ).count()

        available_count = db.query(Availability).filter_by(
            is_available=True
        ).count()

        print("\n========== AVAILABILITY SUMMARY ==========")
        print("Total Employees:", len(employees))
        print("New Records Inserted:", inserted)
        print("Existing Records Updated:", updated)
        print("Total Availability Records:", total)
        print("Weekly Off Records:", weekly_off_count)
        print("Available Records:", available_count)

        print("\nWEEKLY OFF DISTRIBUTION:")

        for weekday in weekdays:
            count = db.query(Availability).filter_by(
                weekday=weekday,
                is_available=False
            ).count()

            print(f"{weekday}: {count} employees")

        print("\nWEEKLY AVAILABILITY CREATED SUCCESSFULLY!")

except Exception as e:
    db.rollback()
    print("Error:", e)

finally:
    db.close()
