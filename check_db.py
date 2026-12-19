
from database.db import SessionLocal
from database.models import (
    Employee,
    Brand,
    Pod,
    Process,
    Assignment
)

db = SessionLocal()

try:

    # =====================================
    # 1. DATABASE VERIFICATION
    # =====================================

    print("\n========== DATABASE VERIFICATION ==========")

    print("Employees:", db.query(Employee).count())
    print("Brands:", db.query(Brand).count())
    print("Pods:", db.query(Pod).count())
    print("Processes:", db.query(Process).count())
    print("Assignments:", db.query(Assignment).count())

    # =====================================
    # 2. BRAND RESOURCE ALLOCATION
    # =====================================

    print("\n========== BRAND RESOURCE ALLOCATION ==========")

    brands = db.query(Brand).order_by(Brand.id).all()

    single_count = 0
    multi_count = 0
    unassigned_count = 0

    for brand in brands:

        employee_ids = (
            db.query(Assignment.employee_id)
            .filter(Assignment.brand_id == brand.id)
            .distinct()
            .all()
        )

        employee_count = len(employee_ids)

        print(
            brand.name,
            "->",
            employee_count,
            "employees"
        )

        if employee_count == 1:
            single_count += 1

        elif employee_count > 1:
            multi_count += 1

        else:
            unassigned_count += 1

    print("\nSingle-resource brands:", single_count)
    print("Multi-resource brands:", multi_count)
    print("Unassigned brands:", unassigned_count)

    # =====================================
    # 3. POD DETAILS
    # =====================================

    print("\n========== POD DETAILS ==========")

    pods = db.query(Pod).order_by(Pod.id).all()

    for pod in pods:

        employee_count = (
            db.query(Employee)
            .filter(Employee.pod_id == pod.id)
            .count()
        )

        print(
            "ID:", pod.id,
            "| Name:", pod.name,
            "| Lead:", pod.lead_name,
            "| Employees:", employee_count
        )

    # =====================================
    # 4. DUPLICATE POD NAME CHECK
    # =====================================

    print("\n========== DUPLICATE POD CHECK ==========")

    pod_names = [pod.name for pod in pods]

    duplicate_names = [
        name for name in set(pod_names)
        if pod_names.count(name) > 1
    ]

    if duplicate_names:
        print("Duplicate Pod Names:", duplicate_names)
    else:
        print("No duplicate Pod names found.")

    # =====================================
    # 5. EMPLOYEE DETAILS
    # =====================================

    print("\n========== EMPLOYEE DETAILS ==========")

    employees = db.query(Employee).order_by(Employee.id).all()

    for employee in employees:
        pod = db.query(Pod).filter_by(
            id=employee.pod_id
        ).first()

        print(
            employee.id,
            employee.name,
            employee.email,
            "->",
            pod.name if pod else "No Pod Assigned"
        )

    # =====================================
    # 6. FINAL VERIFICATION
    # =====================================

    print("\n========== FINAL VERIFICATION ==========")

    if (
        db.query(Employee).count() == 30
        and db.query(Brand).count() == 10
        and db.query(Process).count() == 30
        and db.query(Assignment).count() == 32
        and single_count == 8
        and multi_count == 2
        and unassigned_count == 0
    ):
        print("Employee, Brand, Process and Assignment checks PASSED!")

    else:
        print("Some database checks need attention.")

finally:
    db.close()
from sqlalchemy import inspect
from database.db import engine

inspector = inspect(engine)

print("\n========== DATABASE TABLES ==========")

for table in inspector.get_table_names():
    print(table)

print("\nRoster table exists:",
      "roster_entries" in inspector.get_table_names())