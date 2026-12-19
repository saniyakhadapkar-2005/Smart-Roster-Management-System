
from database.db import SessionLocal
from database.models import (
    Employee,
    Availability,
    Leave,
    PublicHoliday,
    CompOff
)

db = SessionLocal()

try:
    print("\n========== STEP 13 DATABASE VERIFICATION ==========")

    print("Employees:", db.query(Employee).count())
    print("Availability:", db.query(Availability).count())
    print("Leaves:", db.query(Leave).count())
    print("Public Holidays:", db.query(PublicHoliday).count())
    print("Comp-Offs:", db.query(CompOff).count())

    print("\nAll Step 13 tables are accessible!")

except Exception as e:
    print("Database Error:", e)

finally:
    db.close()
