from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=20)
    employee_id: Optional[str] = Field(default=None, max_length=60)
    enrollment_number: Optional[str] = Field(default=None, max_length=80)
    password: str = Field(..., min_length=1)
    expected_role: Optional[str] = Field(default=None, pattern="^(admin|teacher|student)$")

    @model_validator(mode="after")
    def require_identifier(self):
        if not (self.email or self.phone or self.employee_id or self.enrollment_number):
            raise ValueError("Phone, Email, Employee ID, or Enrollment Number is required.")
        return self


class TeacherRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: Optional[EmailStr] = None
    phone: str = Field(..., min_length=7, max_length=30)
    employee_id: str = Field(..., min_length=2, max_length=60)
    department: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    confirm_password: str = Field(..., min_length=6, max_length=128)

    @field_validator("full_name", "employee_id", "department", "phone", mode="before")
    @classmethod
    def strip_text(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm password do not match.")
        return self


class StudentRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    enrollment_number: str = Field(..., min_length=2, max_length=80)
    roll_number: str = Field(..., min_length=1, max_length=50)
    email: Optional[EmailStr] = None
    phone: str = Field(..., min_length=7, max_length=30)
    branch_id: Optional[int] = Field(default=None, gt=0)
    semester_id: Optional[int] = Field(default=None, gt=0)
    section_id: Optional[int] = Field(default=None, gt=0)
    branch: Optional[str] = Field(default=None, max_length=120)
    semester: Optional[str] = Field(default=None, max_length=80)
    section: Optional[str] = Field(default=None, max_length=30)
    password: str = Field(..., min_length=6, max_length=128)
    confirm_password: str = Field(..., min_length=6, max_length=128)

    @field_validator("full_name", "enrollment_number", "roll_number", "phone", "branch", "semester", "section", mode="before")
    @classmethod
    def strip_text(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def validate_fields(self):
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm password do not match.")
        if not (self.branch_id or self.branch):
            raise ValueError("Branch is required.")
        if not (self.semester_id or self.semester):
            raise ValueError("Semester is required.")
        if not (self.section_id or self.section):
            raise ValueError("Section is required.")
        return self


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    phone: Optional[str] = Field(default=None, min_length=7, max_length=30)
    department: Optional[str] = Field(default=None, min_length=2, max_length=120)
    designation: Optional[str] = Field(default=None, max_length=100)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)
    confirm_password: str = Field(..., min_length=6, max_length=128)

    @model_validator(mode="after")
    def passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirm password do not match.")
        return self


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class AdminSendLoginOtpRequest(BaseModel):
    phone: str = Field(..., min_length=10, max_length=20)
    password: str = Field(..., min_length=1)


class AdminVerifyLoginOtpRequest(BaseModel):
    phone: str = Field(..., min_length=10, max_length=20)
    otp: str = Field(..., pattern="^\\d{6}$")


class AdminSendResetOtpRequest(BaseModel):
    phone: str = Field(..., min_length=10, max_length=20)


class AdminResetPasswordOtpRequest(BaseModel):
    phone: str = Field(..., min_length=10, max_length=20)
    otp: str = Field(..., pattern="^\\d{6}$")
    new_password: str = Field(..., min_length=6, max_length=128)
    confirm_password: str = Field(..., min_length=6, max_length=128)

    @model_validator(mode="after")
    def passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirm password do not match.")
        return self


class AdminSendRecoveryEmailOtpRequest(BaseModel):
    recovery_email: EmailStr


class AdminResetViaRecoveryEmailRequest(BaseModel):
    recovery_email: EmailStr
    otp: str = Field(..., pattern="^\\d{6}$")
    new_password: str = Field(..., min_length=6, max_length=128)
    confirm_password: str = Field(..., min_length=6, max_length=128)
    new_phone: Optional[str] = Field(default=None, min_length=10, max_length=20)

    @model_validator(mode="after")
    def passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirm password do not match.")
        return self
