
from datetime import date

from database.db import SessionLocal
from database.models import PublicHoliday, Brand

db = SessionLocal()

# =====================================
# 1. SAMPLE PUBLIC HOLIDAY DATA
# =====================================

holiday_data = [

    {
        "name": "Republic Day",
        "holiday_date": date(2027, 1, 26),
        "applies_to_all": True,
        "brand_name": None
    },

    {
        "name": "Independence Day",
        "holiday_date": date(2027, 8, 15),
        "applies_to_all": True,
        "brand_name": None
    },

    {
        "name": "Gandhi Jayanti",
        "holiday_date": date(2027, 10, 2),
        "applies_to_all": True,
        "brand_name": None
    },

    {
        "name": "GlowNest Special Holiday",
        "holiday_date": date(2027, 3, 10),
        "applies_to_all": False,
        "brand_name": "GlowNest"
    },

    {
        "name": "UrbanThread Special Holiday",
        "holiday_date": date(2027, 3, 20),
        "applies_to_all": False,
        "brand_name": "UrbanThread"
    }

]


# =====================================
# 2. INSERT / UPDATE HOLIDAYS
# =====================================

try:

    print("\n========== PUBLIC HOLIDAY SETUP ==========")

    inserted = 0
    updated = 0

    for item in holiday_data:

        # Company-wide holiday
        if item["applies_to_all"]:

            if item["brand_name"] is not None:
                raise ValueError(
                    "Company-wide holiday cannot have a brand name."
                )

            brand_id = None

        # Brand-specific holiday
        else:

            if not item["brand_name"]:
                raise ValueError(
                    "Brand name is required for a brand-specific holiday."
                )

            brand = db.query(Brand).filter_by(
                name=item["brand_name"]
            ).first()

            if not brand:
                raise ValueError(
                    f"Brand not found: {item['brand_name']}"
                )

            brand_id = brand.id

        # Check whether holiday already exists
        existing_holiday = db.query(PublicHoliday).filter(
            PublicHoliday.holiday_date == item["holiday_date"],
            PublicHoliday.brand_id.is_(None)
            if brand_id is None
            else PublicHoliday.brand_id == brand_id
        ).first()

        if existing_holiday:

            existing_holiday.name = item["name"]
            existing_holiday.applies_to_all = item["applies_to_all"]

            updated += 1

            print("Updated:", item["name"])

        else:

            new_holiday = PublicHoliday(
                name=item["name"],
                holiday_date=item["holiday_date"],
                applies_to_all=item["applies_to_all"],
                brand_id=brand_id
            )

            db.add(new_holiday)

            inserted += 1

            print("Inserted:", item["name"])

    db.commit()

    # =====================================
    # 3. DISPLAY SUMMARY
    # =====================================

    total = db.query(PublicHoliday).count()

    print("\n========== HOLIDAY SUMMARY ==========")

    print("New Holidays Inserted:", inserted)
    print("Existing Holidays Updated:", updated)
    print("Total Holidays in Database:", total)

    print("\nPUBLIC HOLIDAYS CREATED SUCCESSFULLY!")


except Exception as e:

    db.rollback()

    print("\nERROR:", e)


finally:

    db.close()
