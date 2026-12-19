
from database.db import SessionLocal
from database.models import Pod, Employee

db = SessionLocal()

try:
    print("Before cleanup:", db.query(Pod).count(), "Pods")

    # Keep the first Pod A, Pod B and Pod C.
    # Move employees from duplicate pods to the original pods.
    for pod_name in ["Pod A", "Pod B", "Pod C"]:
        pods = (
            db.query(Pod)
            .filter(Pod.name == pod_name)
            .order_by(Pod.id)
            .all()
        )

        if not pods:
            print(f"{pod_name} not found")
            continue

        original_pod = pods[0]

        for duplicate_pod in pods[1:]:
            db.query(Employee).filter(
                Employee.pod_id == duplicate_pod.id
            ).update(
                {Employee.pod_id: original_pod.id},
                synchronize_session=False
            )

            db.delete(duplicate_pod)
            print(f"Deleted duplicate: {pod_name}, ID: {duplicate_pod.id}")

    db.commit()

    print("\nCleanup completed!")
    print("Total Pods:", db.query(Pod).count())

    for pod in db.query(Pod).order_by(Pod.id).all():
        count = db.query(Employee).filter(
            Employee.pod_id == pod.id
        ).count()

        print(
            f"{pod.name} | Lead: {pod.lead_name} | Employees: {count}"
        )

except Exception as e:
    db.rollback()
    print("Error:", e)

finally:
    db.close()
