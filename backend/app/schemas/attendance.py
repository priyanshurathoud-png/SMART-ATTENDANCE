from datetime import date
from typing import List, Optional
from pydantic import BaseModel, Field


class AttendanceRecordInput(BaseModel):
    student_id: int = Field(..., gt=0)
    status: str = Field(..., pattern="^(present|absent)$")
    remarks: Optional[str] = Field(default=None, max_length=255)


class AttendanceBulkSubmit(BaseModel):
    class_id: int = Field(..., gt=0)
    subject_id: int = Field(..., gt=0)
    date: date
    records: List[AttendanceRecordInput] = Field(..., min_length=1)


class HolidayCreate(BaseModel):
    date: date
    title: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(default=None, max_length=255)
