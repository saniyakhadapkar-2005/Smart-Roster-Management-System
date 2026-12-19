
from database.db import SessionLocal
from database.models import (
    Process,
    CoverageRule,
    ProcessWorkingRule
)

db = SessionLocal()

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

    print("\n========== WEEKLY WORKING RULE SETUP ==========")

    processes = db.query(Process).all()

    inserted = 0
    updated = 0

    for process in processes:

        coverage = db.query(CoverageRule).filter_by(
            process_id=process.id
        ).first()

        if not coverage:
            raise ValueError(
                f"Coverage rule missing for process ID {process.id}"
            )

        for weekday in weekdays:

            # Customer Support: Monday to Saturday
            # Abandoned Cart: Monday to Sunday
            # NDR: Monday to Sunday

            if process.name == "Customer Support":
                is_working = weekday != "Sunday"

            elif process.name in ["Abandoned Cart", "NDR"]:
                is_working = True

            else:
                is_working = weekday != "Sunday"

            rule = db.query(ProcessWorkingRule).filter_by(
                process_id=process.id,
                weekday=weekday
            ).first()

            if rule:

                rule.is_working_day = is_working
                rule.minimum_staff = coverage.minimum_staff
                updated += 1

            else:

                rule = ProcessWorkingRule(
                    process_id=process.id,
                    weekday=weekday,
                    is_working_day=is_working,
                    minimum_staff=coverage.minimum_staff
                )

                db.add(rule)
                inserted += 1

        print(
            f"Configured: {process.name} | "
            f"Brand ID: {process.brand_id}"
        )

    db.commit()

    print("\n========== WORKING RULE SUMMARY ==========")

    print("Total Processes:", len(processes))
    print("New Rules:", inserted)
    print("Updated Rules:", updated)

    total = db.query(ProcessWorkingRule).count()

    print("Total Weekly Rules:", total)

    print("\nWEEKLY WORKING RULES CREATED SUCCESSFULLY!")

except Exception as e:

    db.rollback()
    print("\nERROR:", e)

finally:

    db.close()
