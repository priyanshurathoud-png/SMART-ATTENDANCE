from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class AdminCreateStudent(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    enrollment_number: str = Field(..., min_length=2, max_length=80)
    roll_number: str = Field(..., min_length=1, max_length=50)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=30)
    branch_id: Optional[int] = Field(default=None, gt=0)
    semester_id: Optional[int] = Field(default=None, gt=0)
    section_id: Optional[int] = Field(default=None, gt=0)
    branch: Optional[str] = Field(default=None, max_length=120)
    semester: Optional[str] = Field(default=None, max_length=80)
    section: Optional[str] = Field(default=None, max_length=30)
    class_id: Optional[int] = Field(default=None, gt=0)
    create_login_account: bool = False
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class AdminUpdateStudent(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    enrollment_number: Optional[str] = Field(default=None, min_length=2, max_length=80)
    roll_number: Optional[str] = Field(default=None, min_length=1, max_length=50)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=30)
    branch_id: Optional[int] = Field(default=None, gt=0)
    semester_id: Optional[int] = Field(default=None, gt=0)
    section_id: Optional[int] = Field(default=None, gt=0)
    class_id: Optional[int] = Field(default=None, gt=0)
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class AdminCreateTeacher(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: Optional[str] = Field(default=None, max_length=30)
    employee_id: str = Field(..., min_length=2, max_length=60)
    department: str = Field(..., min_length=2, max_length=120)
    designation: Optional[str] = Field(default="Assistant Professor", max_length=100)
    password: str = Field(..., min_length=6, max_length=128)


class AdminUpdateTeacher(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=30)
    employee_id: Optional[str] = Field(default=None, min_length=2, max_length=60)
    department: Optional[str] = Field(default=None, min_length=2, max_length=120)
    designation: Optional[str] = Field(default=None, max_length=100)
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class RejectionReason(BaseModel):
    reason: Optional[str] = Field(default="Does not meet verification criteria.", max_length=255)
