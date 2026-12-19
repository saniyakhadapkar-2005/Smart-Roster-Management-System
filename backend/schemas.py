"""Pydantic request models (input validation)."""
from datetime import date
from typing import Dict, List, Optional, Union

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    role: str                              # "Admin" or "Employee"
    username: str                          # admin username, or the employee's name
    password: Optional[str] = None         # required for Admin only
    email: Optional[str] = None            # only needed if two employees share a name


class MyLeaveIn(BaseModel):
    start_date: date
    end_date: date
    leave_type: str = "Planned Leave"


class EmployeeIn(BaseModel):
    name: str = Field(min_length=1)
    email: str
    pod_id: Optional[int] = None
    process_ids: List[int] = []
    weekly_offs: List[str] = []


class EmployeeUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    pod_id: Optional[int] = None
    is_active: Optional[bool] = None


class IdList(BaseModel):
    process_ids: List[int] = []


class WeeklyOffs(BaseModel):
    off_days: List[str] = []


class PodIn(BaseModel):
    name: str = Field(min_length=1)
    lead_name: str = Field(min_length=1)


class PodUpdate(BaseModel):
    name: Optional[str] = None
    lead_name: Optional[str] = None


class BrandIn(BaseModel):
    name: str = Field(min_length=1)


class BrandUpdate(BaseModel):
    name: Optional[str] = None
    is_active: Optional[bool] = None


class ProcessIn(BaseModel):
    brand_id: int
    name: str = Field(min_length=1)
    working_days: Optional[List[str]] = None
    minimum_staff: int = Field(default=1, ge=0, le=50)
    works_public_holiday: bool = False


class ProcessUpdate(BaseModel):
    name: Optional[str] = None
    is_active: Optional[bool] = None


class ProcessRules(BaseModel):
    working_days: List[str]
    minimum_staff: Union[int, Dict[str, int]] = 1
    works_public_holiday: bool = False


class LeaveIn(BaseModel):
    employee_id: int
    start_date: date
    end_date: date
    leave_type: str = "Planned Leave"


class StatusIn(BaseModel):
    status: str


class HolidayIn(BaseModel):
    name: str = Field(min_length=1)
    holiday_date: date
    applies_to_all: bool = True
    brand_id: Optional[int] = None


class CompOffIn(BaseModel):
    employee_id: int
    earned_on: date
    comp_off_date: date
    reason: str = Field(min_length=1)


class BackupIn(BaseModel):
    employee_id: int
    process_id: int
    status: str = "Pending Training"
    emergency_reserve: bool = False


class ReserveIn(BaseModel):
    emergency_reserve: bool


class GenerateIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    mode: str = "fill"
    confirm_regenerate: bool = False


class PeriodIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)


class EntryAdd(BaseModel):
    employee_id: int
    process_id: int
    roster_date: date
    note: str = ""


class EntryEdit(BaseModel):
    employee_id: int
    note: str = ""


class ValidateIn(BaseModel):
    employee_id: int
    process_id: int
    roster_date: date
    ignore_entry_id: Optional[int] = None


class SettingsIn(BaseModel):
    values: Dict[str, Union[str, int, bool]]
