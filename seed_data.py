
from database.db import SessionLocal
from database.models import Pod, Employee, Brand, Process, Assignment

db = SessionLocal()

try:

    print("\n========== SMART ROSTER SEED DATA ==========")

    # =====================================
    # 1. CREATE 3 PODS
    # =====================================

    pod_data = [
        {"name": "Pod A", "lead_name": "Rahul"},
        {"name": "Pod B", "lead_name": "Priya"},
        {"name": "Pod C", "lead_name": "Amit"}
    ]

    pod_records = {}

    for item in pod_data:

        pod = db.query(Pod).filter_by(
            name=item["name"]
        ).first()

        if not pod:
            pod = Pod(
                name=item["name"],
                lead_name=item["lead_name"]
            )
            db.add(pod)
            db.flush()

        pod_records[item["name"]] = pod

    db.commit()

    print("3 Pods ready!")


    # =====================================
    # 2. CREATE 30 EMPLOYEES
    # =====================================

    employee_records = {}

    for i in range(1, 31):

        employee_name = f"Employee {i}"
        employee_email = f"employee{i}@example.com"

        # Distribute 10 employees per pod
        if i <= 10:
            pod = pod_records["Pod A"]
        elif i <= 20:
            pod = pod_records["Pod B"]
        else:
            pod = pod_records["Pod C"]

        employee = db.query(Employee).filter_by(
            email=employee_email
        ).first()

        if not employee:
            employee = Employee(
                name=employee_name,
                email=employee_email,
                pod_id=pod.id
            )
            db.add(employee)
            db.flush()
        else:
            employee.name = employee_name
            employee.pod_id = pod.id

        employee_records[i] = employee

    db.commit()

    print("30 Employees ready!")


    # =====================================
    # 3. CREATE 10 D2C BRANDS
    # =====================================

    brand_names = [
        "GlowNest",
        "UrbanThread",
        "PureHarvest",
        "HomeAura",
        "FitFuel",
        "PawCare",
        "TechTrove",
        "DailyDose",
        "LuxeLoop",
        "FreshBite"
    ]

    brand_records = {}

    for i, brand_name in enumerate(brand_names, start=1):

        brand = db.query(Brand).filter_by(
            name=brand_name
        ).first()

        if not brand:
            brand = Brand(name=brand_name)
            db.add(brand)
            db.flush()

        brand_records[i] = brand

    db.commit()

    print("10 D2C Brands ready!")


    # =====================================
    # 4. CREATE 30 PROCESSES
    # =====================================

    process_names = [
        "Customer Support",
        "Abandoned Cart",
        "NDR"
    ]

    process_records = {}

    for brand_number in range(1, 11):

        brand = brand_records[brand_number]

        for process_name in process_names:

            process = db.query(Process).filter_by(
                name=process_name,
                brand_id=brand.id
            ).first()

            if not process:
                process = Process(
                    name=process_name,
                    brand_id=brand.id
                )
                db.add(process)
                db.flush()

            process_records[
                (brand_number, process_name)
            ] = process

    db.commit()

    print("30 Processes ready!")


    # =====================================
    # 5. RESET OLD ASSIGNMENTS
    # =====================================

    db.query(Assignment).delete()
    db.commit()

    print("Old assignments cleared!")


    # =====================================
    # 6. CREATE EMPLOYEE ASSIGNMENTS
    # =====================================

    assignment_count = 0

    # First 8 brands:
    # One dedicated employee handles all 3 processes.

    for brand_number in range(1, 9):

        employee = employee_records[brand_number]
        brand = brand_records[brand_number]

        for process_name in process_names:

            process = process_records[
                (brand_number, process_name)
            ]

            assignment = Assignment(
                employee_id=employee.id,
                brand_id=brand.id,
                process_id=process.id
            )

            db.add(assignment)
            assignment_count += 1


    # Last 2 brands:
    # Three employees handle different processes.

    for brand_number in range(9, 11):

        brand = brand_records[brand_number]

        # Three employees per brand
        employee_start = 9 if brand_number == 9 else 12

        for index, process_name in enumerate(process_names):

            employee = employee_records[
                employee_start + index
            ]

            process = process_records[
                (brand_number, process_name)
            ]

            assignment = Assignment(
                employee_id=employee.id,
                brand_id=brand.id,
                process_id=process.id
            )

            db.add(assignment)
            assignment_count += 1

    db.commit()


    # =====================================
    # 7. DISPLAY DATABASE SUMMARY
    # =====================================

    print("\n========== DATABASE SUMMARY ==========")

    print("Total Pods:", db.query(Pod).count())
    print("Total Employees:", db.query(Employee).count())
    print("Total Brands:", db.query(Brand).count())
    print("Total Processes:", db.query(Process).count())
    print("Total Assignments:", db.query(Assignment).count())

    print("\n========== BRAND RESOURCE ALLOCATION ==========")

    for brand_number in range(1, 11):

        brand = brand_records[brand_number]

        assigned_employees = (
            db.query(Assignment.employee_id)
            .filter_by(brand_id=brand.id)
            .distinct()
            .count()
        )

        print(
            f"{brand.name} -> {assigned_employees} employees"
        )

    print("\nSEED DATA CREATED SUCCESSFULLY!")


except Exception as e:

    db.rollback()
    print("\nERROR:", e)

finally:

    db.close()
