
from database.db import SessionLocal
from database.models import Brand

db = SessionLocal()

brand_names = {
    "Brand A": "GlowNest",
    "Brand B": "UrbanThread",
    "Brand C": "PureHarvest",
    "Brand D": "HomeAura",
    "Brand E": "FitFuel",
    "Brand F": "PawCare",
    "Brand G": "TechTrove",
    "Brand H": "DailyDose",
    "Brand I": "LuxeLoop",
    "Brand J": "FreshBite"
}

try:
    print("\n========== BRAND RENAMING ==========")

    for old_name, new_name in brand_names.items():

        brand = db.query(Brand).filter_by(
            name=old_name
        ).first()

        if brand:
            brand.name = new_name
            print(f"{old_name} -> {new_name}")

        else:
            existing = db.query(Brand).filter_by(
                name=new_name
            ).first()

            if existing:
                print(f"{new_name} already exists!")
            else:
                raise ValueError(
                    f"Brand not found: {old_name}"
                )

    db.commit()

    print("\n========== UPDATED BRANDS ==========")

    brands = db.query(Brand).order_by(Brand.id).all()

    for brand in brands:
        print(brand.id, "-", brand.name)

    print("\nBRANDS UPDATED SUCCESSFULLY!")

except Exception as e:
    db.rollback()
    print("Error:", e)

finally:
    db.close()
