from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.database.session import Base


def utcnow():
    return datetime.now(timezone.utc)


class Branch(Base):
    __tablename__ = "branches"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)
    code = Column(String(30), unique=True, nullable=False, index=True)
    description = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    classes = relationship("ClassRoom", back_populates="branch", cascade="all, delete-orphan")
    subjects = relationship("Subject", back_populates="branch", cascade="all, delete-orphan")
    students = relationship("Student", back_populates="branch")


class Semester(Base):
    __tablename__ = "semesters"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(80), nullable=False)
    number = Column(Integer, unique=True, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    classes = relationship("ClassRoom", back_populates="semester", cascade="all, delete-orphan")
    subjects = relationship("Subject", back_populates="semester", cascade="all, delete-orphan")
    students = relationship("Student", back_populates="semester")


class Section(Base):
    __tablename__ = "sections"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(30), unique=True, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    classes = relationship("ClassRoom", back_populates="section", cascade="all, delete-orphan")
    students = relationship("Student", back_populates="section")


class ClassRoom(Base):
    __tablename__ = "classes"
    __table_args__ = (
        UniqueConstraint(
            "branch_id",
            "semester_id",
            "section_id",
            "academic_year",
            name="uq_class_branch_sem_sec_year",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), unique=True, nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    semester_id = Column(Integer, ForeignKey("semesters.id", ondelete="CASCADE"), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    academic_year = Column(String(20), nullable=False, default="2026-27")
    created_at = Column(DateTime, nullable=False, default=utcnow)

    branch = relationship("Branch", back_populates="classes")
    semester = relationship("Semester", back_populates="classes")
    section = relationship("Section", back_populates="classes")
    teacher_assignments = relationship(
        "TeacherAssignment", back_populates="classroom", cascade="all, delete-orphan"
    )
    student_enrollments = relationship(
        "StudentEnrollment", back_populates="classroom", cascade="all, delete-orphan"
    )
    attendance_records = relationship(
        "Attendance", back_populates="classroom", cascade="all, delete-orphan"
    )


class Subject(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(40), unique=True, nullable=False, index=True)
    name = Column(String(150), nullable=False)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="CASCADE"), nullable=False)
    semester_id = Column(Integer, ForeignKey("semesters.id", ondelete="CASCADE"), nullable=False)
    credits = Column(Integer, nullable=False, default=4)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    branch = relationship("Branch", back_populates="subjects")
    semester = relationship("Semester", back_populates="subjects")
    teacher_assignments = relationship(
        "TeacherAssignment", back_populates="subject", cascade="all, delete-orphan"
    )
    attendance_records = relationship(
        "Attendance", back_populates="subject", cascade="all, delete-orphan"
    )
