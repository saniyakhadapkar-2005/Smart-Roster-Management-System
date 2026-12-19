
from database.db import SessionLocal
from database.models import (
    Employee,
    Assignment,
    Brand,
    Process,
    RosterEntry
)


def analyze_backup_resources(db):

    print("\n==========================================")
    print(" BACKUP RESOURCE ANALYSIS")
    print("==========================================")

    employees = db.query(Employee).order_by(
        Employee.id
    ).all()

    assigned_employee_ids = set()

    total_primary_assignments = 0

    for employee in employees:

        assignments = db.query(Assignment).filter_by(
            employee_id=employee.id
        ).all()

        if assignments:
            assigned_employee_ids.add(employee.id)

        total_primary_assignments += len(assignments)

        print("\n------------------------------------------")
        print("Employee ID:", employee.id)
        print("Employee Name:", employee.name)

        if not assignments:
            print("Assignment Type: NOT ASSIGNED")
            print("Backup Availability: POTENTIAL BACKUP")

        else:
            print("Assignment Type: PRIMARY")

            for assignment in assignments:

                brand = db.query(Brand).filter_by(
                    id=assignment.brand_id
                ).first()

                process = db.query(Process).filter_by(
                    id=assignment.process_id
                ).first()

                brand_name = brand.name if brand else "Unknown"
                process_name = process.name if process else "Unknown"

                print(
                    f"Brand: {brand_name} | Process: {process_name}"
                )

    # --------------------------------------
    # AVAILABLE BACKUP EMPLOYEES
    # --------------------------------------

    backup_employees = [
        employee
        for employee in employees
        if employee.id not in assigned_employee_ids
    ]

    # --------------------------------------
    # SUMMARY
    # --------------------------------------

    print("\n==========================================")
    print(" BACKUP RESOURCE SUMMARY")
    print("==========================================")

    print("Total Employees:", len(employees))
    print("Employees with Primary Assignments:", len(assigned_employee_ids))
    print("Potential Backup Employees:", len(backup_employees))
    print("Total Primary Assignments:", total_primary_assignments)

    print("\nPotential Backup Employee List:")

    for employee in backup_employees:
        print(f"{employee.id} - {employee.name}")

    total_roster_entries = db.query(RosterEntry).count()

    print("\nExisting Roster Entries:", total_roster_entries)

    print("\nDatabase Modified: NO")
    print("Existing Assignments: PRESERVED")
    print("Existing Roster: PRESERVED")


if __name__ == "__main__":

    db = SessionLocal()

    try:
        analyze_backup_resources(db)

    except Exception as error:
        print("\nERROR:", error)

    finally:
        db.close()
