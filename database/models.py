
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    ForeignKey,
    Date,
    DateTime,
    Index,
    UniqueConstraint
)

from database.db import Base


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

# --------------------------------
# 1. POD
# --------------------------------

class Pod(Base):
    __tablename__ = "pods"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    lead_name = Column(String, nullable=False)


# --------------------------------
# 2. EMPLOYEE
# --------------------------------

class Employee(Base):
    __tablename__ = "employees"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    pod_id = Column(Integer, ForeignKey("pods.id"))
    is_active = Column(Boolean, default=True, nullable=False, server_default="1")


# --------------------------------
# 3. BRAND
# --------------------------------

class Brand(Base):
    __tablename__ = "brands"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False, server_default="1")


# --------------------------------
# 4. PROCESS
# --------------------------------

class Process(Base):
    __tablename__ = "processes"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    brand_id = Column(Integer, ForeignKey("brands.id"))
    is_active = Column(Boolean, default=True, nullable=False, server_default="1")


# --------------------------------
# 5. ASSIGNMENT
# --------------------------------

class Assignment(Base):
    __tablename__ = "assignments"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"))
    brand_id = Column(Integer, ForeignKey("brands.id"))
    process_id = Column(Integer, ForeignKey("processes.id"))


# --------------------------------
# 6. EMPLOYEE AVAILABILITY
# --------------------------------

class Availability(Base):
    __tablename__ = "availability"

    id = Column(Integer, primary_key=True, index=True)

    employee_id = Column(
        Integer,
        ForeignKey("employees.id"),
        nullable=False
    )

    weekday = Column(String, nullable=False)

    # True = Available
    # False = Weekly Off

    is_available = Column(Boolean, default=True, nullable=False)


# --------------------------------
# 7. PLANNED LEAVE
# --------------------------------

class Leave(Base):
    __tablename__ = "leaves"

    id = Column(Integer, primary_key=True, index=True)

    employee_id = Column(
        Integer,
        ForeignKey("employees.id"),
        nullable=False
    )

    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)

    # Example: Planned Leave, Sick Leave

    leave_type = Column(String, nullable=False)

    # Pending / Approved / Rejected

    status = Column(String, default="Pending", nullable=False)


# --------------------------------
# 8. PUBLIC HOLIDAYS
# --------------------------------

class PublicHoliday(Base):
    __tablename__ = "public_holidays"

    id = Column(Integer, primary_key=True, index=True)

    name = Column(String, nullable=False)

    holiday_date = Column(Date, nullable=False)

    # True = Holiday applies to all brands
    # False = Holiday applies to a specific brand

    applies_to_all = Column(Boolean, default=True, nullable=False)

    # Optional brand-specific holiday

    brand_id = Column(
        Integer,
        ForeignKey("brands.id"),
        nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "holiday_date",
            "brand_id",
            name="uq_holiday_date_brand"
        ),
    )


# --------------------------------
# 9. COMP-OFF
# --------------------------------

class CompOff(Base):
    __tablename__ = "comp_offs"

    id = Column(Integer, primary_key=True, index=True)

    employee_id = Column(
        Integer,
        ForeignKey("employees.id"),
        nullable=False
    )

    # Date on which employee worked extra

    earned_on = Column(Date, nullable=False)

    # Date on which employee wants comp-off

    comp_off_date = Column(Date, nullable=False)

    reason = Column(String, nullable=False)

    # Pending / Approved / Rejected

    status = Column(String, default="Pending", nullable=False)


# --------------------------------
# 10. COVERAGE RULE
# --------------------------------

class CoverageRule(Base):
    __tablename__ = "coverage_rules"

    id = Column(Integer, primary_key=True, index=True)

    process_id = Column(
        Integer,
        ForeignKey("processes.id")
    )

    works_sunday = Column(Boolean, default=False)

    works_public_holiday = Column(Boolean, default=False)

    minimum_staff = Column(Integer, default=1)

class ProcessWorkingRule(Base):

    __tablename__ = "process_working_rules"

    id = Column(Integer, primary_key=True, index=True)

    process_id = Column(
        Integer,
        ForeignKey("processes.id"),
        nullable=False
    )

    weekday = Column(String, nullable=False)

    is_working_day = Column(Boolean, default=True)

    minimum_staff = Column(Integer, default=1)

    __table_args__ = (
        UniqueConstraint(
            "process_id",
            "weekday",
            name="uq_process_weekday"
        ),
    )

class RosterEntry(Base):

    __tablename__ = "roster_entries"

    id = Column(Integer, primary_key=True, index=True)

    employee_id = Column(
        Integer,
        ForeignKey("employees.id"),
        nullable=False
    )

    brand_id = Column(
        Integer,
        ForeignKey("brands.id"),
        nullable=False
    )

    process_id = Column(
        Integer,
        ForeignKey("processes.id"),
        nullable=False
    )

    roster_date = Column(Date, nullable=False)

    status = Column(String, default="Assigned")

    # Primary / Backup / Manual  (how the entry was created)
    source = Column(String, default="Primary", nullable=False, server_default="Primary")

    __table_args__ = (
        UniqueConstraint(
            "employee_id",
            "process_id",
            "roster_date",
            name="uq_employee_process_roster_date"
        ),
        Index("ix_roster_date", "roster_date"),
        Index("ix_roster_employee_date", "employee_id", "roster_date"),
    )

class BackupAssignment(Base):
    __tablename__ = "backup_assignments"

    __table_args__ = (
        UniqueConstraint(
            "employee_id",
            "process_id",
            name="uq_backup_employee_process"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    employee_id = Column(
        Integer,
        ForeignKey("employees.id"),
        nullable=False
    )

    brand_id = Column(
        Integer,
        ForeignKey("brands.id"),
        nullable=False
    )

    process_id = Column(
        Integer,
        ForeignKey("processes.id"),
        nullable=False
    )

    status = Column(
        String,
        default="Pending Training",
        nullable=False
    )

    # Emergency reserves are only used after regular backups are exhausted
    is_emergency_reserve = Column(Boolean, default=False, nullable=False, server_default="0")

    created_at = Column(DateTime, default=_now, nullable=True)


# --------------------------------
# NEW TABLES (added by RosterIQ)
# --------------------------------

class RosterPeriod(Base):
    """One row per roster month: Draft / Published workflow."""
    __tablename__ = "roster_periods"

    id = Column(Integer, primary_key=True, index=True)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    status = Column(String, default="Draft", nullable=False)  # Draft / Published
    generated_at = Column(DateTime, nullable=True)
    published_at = Column(DateTime, nullable=True)
    published_by = Column(String, nullable=True)

    __table_args__ = (UniqueConstraint("year", "month", name="uq_roster_period"),)


class RosterAudit(Base):
    """Immutable history of roster changes."""
    __tablename__ = "roster_audit"

    id = Column(Integer, primary_key=True, index=True)
    action = Column(String, nullable=False)  # GENERATE / EDIT / ADD / REMOVE / PUBLISH / UNPUBLISH / REGENERATE
    roster_date = Column(Date, nullable=True)
    entry_id = Column(Integer, nullable=True)  # no FK: entry may be deleted later
    employee_id = Column(Integer, nullable=True)
    old_employee_id = Column(Integer, nullable=True)
    brand_id = Column(Integer, nullable=True)
    process_id = Column(Integer, nullable=True)
    details = Column(String, nullable=True)
    performed_by = Column(String, nullable=False, default="system")
    performed_at = Column(DateTime, default=_now, nullable=False)

    __table_args__ = (Index("ix_audit_date", "roster_date"),)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="viewer")  # admin / manager / viewer
    is_active = Column(Boolean, default=True, nullable=False)


class AppSetting(Base):
    """Scheduling configuration stored in the DB (no hardcoded rules)."""
    __tablename__ = "app_settings"

    key = Column(String, primary_key=True)
    value = Column(String, nullable=False)


class LeaveAudit(Base):
    """History of leave requests: who submitted / approved / rejected, and when."""
    __tablename__ = "leave_audit"

    id = Column(Integer, primary_key=True, index=True)
    leave_id = Column(Integer, ForeignKey("leaves.id"), nullable=False, index=True)
    employee_id = Column(Integer, nullable=False)
    action = Column(String, nullable=False)  # SUBMITTED / APPROVED / REJECTED
    performed_by = Column(String, nullable=False)
    performed_at = Column(DateTime, default=_now, nullable=False)
    details = Column(String, nullable=True)
