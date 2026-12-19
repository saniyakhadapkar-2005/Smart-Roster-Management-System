
from database.db import SessionLocal
from database.models import Process, CoverageRule

db = SessionLocal()

try:

    print("\n========== COVERAGE RULE SETUP ==========")

    processes = db.query(Process).order_by(Process.id).all()

    if not processes:
        raise ValueError("No processes found. Run seed_data.py first.")

    inserted = 0
    updated = 0

    for process in processes:

        # ---------------------------------
        # 1. DEFINE PROCESS-WISE RULES
        # ---------------------------------

        if process.name == "Customer Support":
            works_sunday = False
            works_public_holiday = False

        elif process.name == "Abandoned Cart":
            works_sunday = True
            works_public_holiday = False

        elif process.name == "NDR":
            works_sunday = True
            works_public_holiday = True

        else:
            works_sunday = False
            works_public_holiday = False

        # Current sample data has one assigned
        # employee per process.
        minimum_staff = 1

        # ---------------------------------
        # 2. CHECK EXISTING RULE
        # ---------------------------------

        rule = db.query(CoverageRule).filter_by(
            process_id=process.id
        ).first()

        if rule:

            rule.works_sunday = works_sunday
            rule.works_public_holiday = works_public_holiday
            rule.minimum_staff = minimum_staff

            updated += 1

            print(f"Updated: {process.name} | Brand ID: {process.brand_id}")

        else:

            rule = CoverageRule(
                process_id=process.id,
                works_sunday=works_sunday,
                works_public_holiday=works_public_holiday,
                minimum_staff=minimum_staff
            )

            db.add(rule)
            inserted += 1

            print(f"Created: {process.name} | Brand ID: {process.brand_id}")

    db.commit()

    # ---------------------------------
    # 3. DISPLAY SUMMARY
    # ---------------------------------

    total_rules = db.query(CoverageRule).count()

    print("\n========== COVERAGE RULE SUMMARY ==========")

    print("Total Processes:", len(processes))
    print("New Rules Created:", inserted)
    print("Existing Rules Updated:", updated)
    print("Total Coverage Rules:", total_rules)

    print("\nCOVERAGE RULES CREATED SUCCESSFULLY!")

except Exception as e:

    db.rollback()
    print("\nERROR:", e)

finally:

    db.close()
