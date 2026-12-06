from typing import Optional
from pydantic import BaseModel, Field


class AnnouncementCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=180)
    message: str = Field(..., min_length=2, max_length=2000)
    target_role: str = Field(default="all", pattern="^(all|teacher|student)$")


class SettingsUpdateRequest(BaseModel):
    attendance_threshold: Optional[int] = Field(default=None, ge=1, le=100)
    near_threshold_margin: Optional[int] = Field(default=None, ge=0, le=30)
    institution_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    academic_year: Optional[str] = Field(default=None, min_length=4, max_length=20)
