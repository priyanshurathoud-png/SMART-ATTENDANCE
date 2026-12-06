from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.database.session import Base


def utcnow():
    return datetime.now(timezone.utc)


class Teacher(Base):
    __tablename__ = "teachers"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    employee_id = Column(String(60), unique=True, nullable=False, index=True)
    department = Column(String(120), nullable=False)
    designation = Column(String(100), nullable=True, default="Assistant Professor")
    created_at = Column(DateTime, nullable=False, default=utcnow)

    user = relationship("User", back_populates="teacher_profile")
    assignments = relationship(
        "TeacherAssignment", back_populates="teacher", cascade="all, delete-orphan"
    )
    attendance_records = relationship("Attendance", back_populates="teacher")


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint(
            "branch_id",
            "semester_id",
            "section_id",
            "roll_number",
            name="uq_student_roll_in_cohort",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), unique=True, nullable=True
    )
    full_name = Column(String(150), nullable=False)
    enrollment_number = Column(String(80), unique=True, nullable=False, index=True)
    roll_number = Column(String(50), nullable=False, index=True)
    email = Column(String(191), nullable=False, index=True)
    phone = Column(String(30), nullable=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    semester_id = Column(Integer, ForeignKey("semesters.id", ondelete="RESTRICT"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="RESTRICT"), nullable=False)
    is_verified = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="student_profile")
    branch = relationship("Branch", back_populates="students")
    semester = relationship("Semester", back_populates="students")
    section = relationship("Section", back_populates="students")
    enrollments = relationship(
        "StudentEnrollment", back_populates="student", cascade="all, delete-orphan"
    )
    attendance_records = relationship(
        "Attendance", back_populates="student", cascade="all, delete-orphan"
    )


class TeacherAssignment(Base):
    __tablename__ = "teacher_assignments"
    __table_args__ = (
        UniqueConstraint(
            "teacher_id", "class_id", "subject_id", name="uq_teacher_class_subject"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    teacher_id = Column(Integer, ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    assigned_at = Column(DateTime, nullable=False, default=utcnow)

    teacher = relationship("Teacher", back_populates="assignments")
    classroom = relationship("ClassRoom", back_populates="teacher_assignments")
    subject = relationship("Subject", back_populates="teacher_assignments")


class StudentEnrollment(Base):
    __tablename__ = "student_enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "class_id", name="uq_student_class_enrollment"),
    )

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    enrolled_at = Column(DateTime, nullable=False, default=utcnow)

    student = relationship("Student", back_populates="enrollments")
    classroom = relationship("ClassRoom", back_populates="student_enrollments")
