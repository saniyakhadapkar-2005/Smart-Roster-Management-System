"""Safe, additive, idempotent migration for RosterIQ.

* Never drops, rewrites or deletes existing rows.
* Takes a timestamped file backup of the SQLite DB before the first change.
* Adds new tables/columns/indexes only when they are missing.
"""
import os
import shutil
from datetime import datetime

from sqlalchemy import inspect, text

from database import models  # noqa: F401  (register models)
from database.db import Base, SessionLocal, ROOT, db_file_path, engine

NEW_COLUMNS = {
    "employees": [("is_active", "BOOLEAN NOT NULL DEFAULT 1")],
    "brands": [("is_active", "BOOLEAN NOT NULL DEFAULT 1")],
    "processes": [("is_active", "BOOLEAN NOT NULL DEFAULT 1")],
    "roster_entries": [("source", "VARCHAR NOT NULL DEFAULT 'Primary'")],
    "backup_assignments": [
        ("is_emergency_reserve", "BOOLEAN NOT NULL DEFAULT 0"),
        ("created_at", "DATETIME"),
    ],
}

INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_roster_date ON roster_entries (roster_date)",
    "CREATE INDEX IF NOT EXISTS ix_roster_employee_date ON roster_entries (employee_id, roster_date)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_availability_employee_weekday ON availability (employee_id, weekday)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_coverage_rule_process ON coverage_rules (process_id)",
]

DEFAULT_SETTINGS = {
    "max_consecutive_days": "6",          # mandatory rest: no more than N working days in a row
    "use_backups_in_generation": "true",  # let the generator use Active backups
    "use_emergency_reserve": "true",      # ...and emergency reserves as a last resort
    "allow_publish_with_gaps": "true",    # publishing with unresolved coverage gaps allowed
}


def snapshot_db(label="manual"):
    """Copy the SQLite file into <db folder>/backups/. Returns path or None."""
    path = db_file_path()
    if not path or not path.exists():
        return None
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{path.stem}_{label}_{datetime.now():%Y%m%d_%H%M%S}.db"
    shutil.copy2(path, target)
    return target


def _pending_changes():
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    pending = [f"create table {t}" for t in Base.metadata.tables if t not in tables]
    for table, cols in NEW_COLUMNS.items():
        if table in tables:
            have = {c["name"] for c in insp.get_columns(table)}
            pending += [f"add {table}.{n}" for n, _ in cols if n not in have]
    return pending, tables


def migrate(backup=True):
    pending, tables = _pending_changes()
    report = {"backup": None, "changes": pending}
    existing_db = bool(tables)
    from services import auth
    need_admin_sync = True
    if "users" in tables:
        chk = SessionLocal()
        try:
            need_admin_sync = not auth.admins_in_sync(chk)
        finally:
            chk.close()
    if need_admin_sync:
        report["changes"] = pending + ["provision authorised admin accounts"]
    if (pending or need_admin_sync) and existing_db and backup:
        report["backup"] = str(snapshot_db("pre_migration"))

    Base.metadata.create_all(bind=engine)

    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in NEW_COLUMNS.items():
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in cols:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
        for stmt in INDEXES:
            try:
                conn.execute(text(stmt))
            except Exception as exc:  # e.g. legacy duplicate rows would block a unique index
                report.setdefault("index_warnings", []).append(f"{stmt[:60]}...: {exc}")

    db = SessionLocal()
    try:
        for k, v in DEFAULT_SETTINGS.items():
            if not db.get(models.AppSetting, k):
                db.add(models.AppSetting(key=k, value=v))
        # every month that already has roster rows gets a (Draft) period record
        months = db.execute(text(
            "SELECT DISTINCT CAST(strftime('%Y', roster_date) AS INTEGER), "
            "CAST(strftime('%m', roster_date) AS INTEGER) FROM roster_entries"
        )).all() if engine.dialect.name == "sqlite" else []
        for y, m in months:
            if not db.query(models.RosterPeriod).filter_by(year=y, month=m).first():
                db.add(models.RosterPeriod(year=y, month=m, status="Draft"))
        db.commit()

        # the two authorised Admin accounts (idempotent; never duplicates; passwords stored hashed)
        from services.auth import ensure_authorized_admins
        res = ensure_authorized_admins(db)
        if any(res.values()):
            report["admins"] = res
    finally:
        db.close()
    return report


if __name__ == "__main__":
    print(migrate())
