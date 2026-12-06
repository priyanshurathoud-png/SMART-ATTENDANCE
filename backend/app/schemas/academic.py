from typing import List, Optional
from pydantic import BaseModel, Field


class BranchCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    code: str = Field(..., min_length=2, max_length=30)
    description: Optional[str] = Field(default=None, max_length=255)


class BranchUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    code: Optional[str] = Field(default=None, min_length=2, max_length=30)
    description: Optional[str] = Field(default=None, max_length=255)


class SemesterCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    number: int = Field(..., ge=1, le=12)


class SemesterUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    number: Optional[int] = Field(default=None, ge=1, le=12)


class SectionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=30)


class SectionUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=30)


class ClassCreate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=150)
    branch_id: int = Field(..., gt=0)
    semester_id: int = Field(..., gt=0)
    section_id: int = Field(..., gt=0)
    academic_year: str = Field(default="2026-27", min_length=4, max_length=20)


class ClassUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    branch_id: Optional[int] = Field(default=None, gt=0)
    semester_id: Optional[int] = Field(default=None, gt=0)
    section_id: Optional[int] = Field(default=None, gt=0)
    academic_year: Optional[str] = Field(default=None, min_length=4, max_length=20)


class SubjectCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=150)
    branch_id: int = Field(..., gt=0)
    semester_id: int = Field(..., gt=0)
    credits: int = Field(default=4, ge=1, le=10)


class SubjectUpdate(BaseModel):
    code: Optional[str] = Field(default=None, min_length=2, max_length=40)
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    branch_id: Optional[int] = Field(default=None, gt=0)
    semester_id: Optional[int] = Field(default=None, gt=0)
    credits: Optional[int] = Field(default=None, ge=1, le=10)


class TeacherAssignmentCreate(BaseModel):
    teacher_id: int = Field(..., gt=0)
    class_id: int = Field(..., gt=0)
    subject_id: int = Field(..., gt=0)


class TeacherBulkAssignment(BaseModel):
    teacher_id: int = Field(..., gt=0)
    assignments: List[dict]  # list of {"class_id": int, "subject_id": int}


class StudentEnrollmentCreate(BaseModel):
    student_id: int = Field(..., gt=0)
    class_id: int = Field(..., gt=0)


class BulkStudentEnrollmentCreate(BaseModel):
    class_id: int = Field(..., gt=0)
    student_ids: List[int] = Field(..., min_length=1)
