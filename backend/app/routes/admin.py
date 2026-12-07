import re
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.auth.dependencies import require_admin
from app.auth.security import hash_password
from app.database.session import get_db
from app.models import (
    ActivityLog,
    Attendance,
    Branch,
    ClassRoom,
    Holiday,
    Section,
    Semester,
    Student,
    StudentEnrollment,
    Subject,
    SystemSetting,
    Teacher,
    TeacherAssignment,
    User,
)
from app.schemas.academic import (
    BranchCreate,
    BranchUpdate,
    BulkStudentEnrollmentCreate,
    ClassCreate,
    ClassUpdate,
    SectionCreate,
    SectionUpdate,
    SemesterCreate,
    SemesterUpdate,
    StudentEnrollmentCreate,
    SubjectCreate,
    SubjectUpdate,
    TeacherAssignmentCreate,
)
from app.schemas.attendance import HolidayCreate
from app.schemas.common import SettingsUpdateRequest
from app.schemas.people import (
    AdminCreateStudent,
    AdminCreateTeacher,
    AdminUpdateStudent,
    AdminUpdateTeacher,
    RejectionReason,
)
from app.services.attendance_calc import compute_attendance_metrics
from app.services.audit import create_notification, get_threshold_settings, log_activity
from app.services.reports import export_students_excel, import_students_excel

router = APIRouter(prefix="/api/admin", tags=["Admin"])


def _sync_student_class_enrollment(db: Session, student: Student, explicit_class_id: Optional[int] = None) -> None:
    target_class = None
    if explicit_class_id:
        target_class = db.query(ClassRoom).filter(ClassRoom.id == explicit_class_id).first()
    else:
        target_class = (
            db.query(ClassRoom)
            .filter(
                ClassRoom.branch_id == student.branch_id,
                ClassRoom.semester_id == student.semester_id,
                ClassRoom.section_id == student.section_id,
            )
            .first()
        )
    if target_class:
        exists = (
            db.query(StudentEnrollment)
            .filter(
                StudentEnrollment.student_id == student.id,
                StudentEnrollment.class_id == target_class.id,
            )
            .first()
        )
        if not exists:
            db.add(StudentEnrollment(student_id=student.id, class_id=target_class.id))


# -------------------- DASHBOARD --------------------

@router.get("/dashboard")
def admin_dashboard(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    today = date.today()
    threshold, near_margin = get_threshold_settings(db)

    total_students = db.query(func.count(Student.id)).scalar() or 0
    total_teachers = db.query(func.count(Teacher.id)).scalar() or 0
    total_classes = db.query(func.count(ClassRoom.id)).scalar() or 0
    total_subjects = db.query(func.count(Subject.id)).scalar() or 0

    present_today = (
        db.query(func.count(Attendance.id))
        .filter(Attendance.date == today, Attendance.status == "present")
        .scalar()
        or 0
    )
    absent_today = (
        db.query(func.count(Attendance.id))
        .filter(Attendance.date == today, Attendance.status == "absent")
        .scalar()
        or 0
    )

    total_att = db.query(func.count(Attendance.id)).scalar() or 0
    total_present = (
        db.query(func.count(Attendance.id))
        .filter(Attendance.status == "present")
        .scalar()
        or 0
    )
    overall = compute_attendance_metrics(total_present, total_att, threshold, near_margin)

    pending_teachers = (
        db.query(User)
        .filter(User.role == "teacher", User.approval_status == "pending")
        .count()
    )
    pending_students = (
        db.query(User)
        .filter(User.role == "student", User.approval_status == "pending")
        .count()
    )

    # Daily trend (last 14 days)
    start_14 = today - timedelta(days=13)
    daily_rows = (
        db.query(Attendance.date, Attendance.status, func.count(Attendance.id))
        .filter(Attendance.date >= start_14, Attendance.date <= today)
        .group_by(Attendance.date, Attendance.status)
        .all()
    )
    daily_map: dict[date, dict[str, int]] = {}
    for d_idx in range(14):
        d_val = start_14 + timedelta(days=d_idx)
        daily_map[d_val] = {"present": 0, "absent": 0}
    for d_val, status_val, cnt in daily_rows:
        if d_val in daily_map:
            daily_map[d_val][status_val] = cnt

    attendance_overview_graph = [
        {
            "date": d_val.isoformat(),
            "label": d_val.strftime("%b %d"),
            "present": counts["present"],
            "absent": counts["absent"],
            "percentage": round(
                (counts["present"] / (counts["present"] + counts["absent"])) * 100, 1
            )
            if (counts["present"] + counts["absent"]) > 0
            else 0.0,
        }
        for d_val, counts in sorted(daily_map.items())
    ]

    # Monthly chart (last 6 months)
    all_att_dates = db.query(Attendance.date, Attendance.status).all()
    monthly_map: dict[str, dict[str, int]] = {}
    for i in range(5, -1, -1):
        ref = (today.replace(day=1) - timedelta(days=i * 28)).replace(day=1)
        key = ref.strftime("%Y-%m")
        if key not in monthly_map:
            monthly_map[key] = {"present": 0, "absent": 0, "label": ref.strftime("%b %Y")}
    for d_val, st_val in all_att_dates:
        key = d_val.strftime("%Y-%m")
        if key in monthly_map:
            monthly_map[key][st_val] = monthly_map[key].get(st_val, 0) + 1

    monthly_chart = [
        {
            "month": k,
            "label": v["label"],
            "present": v["present"],
            "absent": v["absent"],
            "percentage": round(
                (v["present"] / (v["present"] + v["absent"])) * 100, 1
            )
            if (v["present"] + v["absent"]) > 0
            else 0.0,
        }
        for k, v in sorted(monthly_map.items())
    ]

    recent_activities = [
        {
            "id": log.id,
            "actor_name": log.actor_name,
            "actor_role": log.actor_role,
            "action": log.action,
            "entity_type": log.entity_type,
            "details": log.details,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        for log in db.query(ActivityLog)
        .order_by(ActivityLog.created_at.desc())
        .limit(8)
        .all()
    ]

    recent_students = []
    for s in db.query(Student).order_by(Student.created_at.desc()).limit(6).all():
        recent_students.append(
            {
                "id": s.id,
                "full_name": s.full_name,
                "enrollment_number": s.enrollment_number,
                "roll_number": s.roll_number,
                "branch": s.branch.code if s.branch else "-",
                "semester": s.semester.number if s.semester else "-",
                "section": s.section.name if s.section else "-",
                "approval_status": s.user.approval_status if s.user else "unclaimed",
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
        )

    teacher_overview = []
    for t in db.query(Teacher).limit(6).all():
        sessions_count = (
            db.query(
                func.count(
                    func.distinct(Attendance.date)
                )
            )
            .filter(Attendance.teacher_id == t.id)
            .scalar()
            or 0
        )
        teacher_overview.append(
            {
                "id": t.id,
                "full_name": t.user.full_name if t.user else "-",
                "employee_id": t.employee_id,
                "department": t.department,
                "approval_status": t.user.approval_status if t.user else "pending",
                "is_active": t.user.is_active if t.user else False,
                "assigned_count": len(t.assignments),
                "sessions_count": sessions_count,
            }
        )

    class_summary = []
    for cls in db.query(ClassRoom).all():
        cls_total = (
            db.query(func.count(Attendance.id))
            .filter(Attendance.class_id == cls.id)
            .scalar()
            or 0
        )
        cls_present = (
            db.query(func.count(Attendance.id))
            .filter(Attendance.class_id == cls.id, Attendance.status == "present")
            .scalar()
            or 0
        )
        m = compute_attendance_metrics(cls_present, cls_total, threshold, near_margin)
        class_summary.append(
            {
                "id": cls.id,
                "name": cls.name,
                "student_count": len(cls.student_enrollments),
                **m,
            }
        )

    return {
        "kpis": {
            "total_students": total_students,
            "total_teachers": total_teachers,
            "total_classes": total_classes,
            "total_subjects": total_subjects,
            "present_today": present_today,
            "absent_today": absent_today,
            "overall_percentage": overall["percentage"],
            "overall_indicator": overall["indicator"],
            "pending_teachers": pending_teachers,
            "pending_students": pending_students,
            "threshold": threshold,
        },
        "attendance_overview_graph": attendance_overview_graph,
        "monthly_chart": monthly_chart,
        "recent_activities": recent_activities,
        "recent_students": recent_students,
        "teacher_overview": teacher_overview,
        "attendance_summary": class_summary,
    }


# -------------------- BRANCHES, SEMESTERS, SECTIONS --------------------

@router.get("/branches")
def list_branches(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [
        {
            "id": b.id,
            "name": b.name,
            "code": b.code,
            "description": b.description,
            "created_at": b.created_at.isoformat() if b.created_at else None,
        }
        for b in db.query(Branch).order_by(Branch.name.asc()).all()
    ]


@router.post("/branches", status_code=status.HTTP_201_CREATED)
def create_branch(
    payload: BranchCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    code = payload.code.strip().upper()
    name = payload.name.strip()
    if db.query(Branch).filter(or_(Branch.code == code, Branch.name == name)).first():
        raise HTTPException(status_code=409, detail="Branch name or code already exists.")
    branch = Branch(name=name, code=code, description=payload.description)
    db.add(branch)
    db.flush()
    log_activity(db, admin, "BRANCH_CREATED", "branch", str(branch.id), f"Created branch {code} - {name}")
    db.commit()
    return {"id": branch.id, "name": branch.name, "code": branch.code, "description": branch.description}


@router.put("/branches/{branch_id}")
def update_branch(
    branch_id: int,
    payload: BranchUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    branch = db.query(Branch).filter(Branch.id == branch_id).first()
    if not branch:
        raise HTTPException(status_code=404, detail="Branch not found.")
    if payload.name:
        branch.name = payload.name.strip()
    if payload.code:
        branch.code = payload.code.strip().upper()
    if payload.description is not None:
        branch.description = payload.description
    log_activity(db, admin, "BRANCH_UPDATED", "branch", str(branch.id), f"Updated branch {branch.code}")
    db.commit()
    return {"id": branch.id, "name": branch.name, "code": branch.code, "description": branch.description}


@router.delete("/branches/{branch_id}")
def delete_branch(branch_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    branch = db.query(Branch).filter(Branch.id == branch_id).first()
    if not branch:
        raise HTTPException(status_code=404, detail="Branch not found.")
    if db.query(Student).filter(Student.branch_id == branch_id).first():
        raise HTTPException(status_code=400, detail="Cannot delete branch with assigned students.")
    code = branch.code
    db.delete(branch)
    log_activity(db, admin, "BRANCH_DELETED", "branch", str(branch_id), f"Deleted branch {code}")
    db.commit()
    return {"message": "Branch deleted."}


@router.get("/semesters")
def list_semesters(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [
        {"id": s.id, "name": s.name, "number": s.number}
        for s in db.query(Semester).order_by(Semester.number.asc()).all()
    ]


@router.post("/semesters", status_code=status.HTTP_201_CREATED)
def create_semester(
    payload: SemesterCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    if db.query(Semester).filter(Semester.number == payload.number).first():
        raise HTTPException(status_code=409, detail="Semester number already exists.")
    sem = Semester(name=payload.name.strip(), number=payload.number)
    db.add(sem)
    db.flush()
    log_activity(db, admin, "SEMESTER_CREATED", "semester", str(sem.id), f"Created {sem.name}")
    db.commit()
    return {"id": sem.id, "name": sem.name, "number": sem.number}


@router.put("/semesters/{semester_id}")
def update_semester(
    semester_id: int,
    payload: SemesterUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    sem = db.query(Semester).filter(Semester.id == semester_id).first()
    if not sem:
        raise HTTPException(status_code=404, detail="Semester not found.")
    if payload.name:
        sem.name = payload.name.strip()
    if payload.number is not None:
        sem.number = payload.number
    db.commit()
    return {"id": sem.id, "name": sem.name, "number": sem.number}


@router.delete("/semesters/{semester_id}")
def delete_semester(semester_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sem = db.query(Semester).filter(Semester.id == semester_id).first()
    if not sem:
        raise HTTPException(status_code=404, detail="Semester not found.")
    if db.query(Student).filter(Student.semester_id == semester_id).first():
        raise HTTPException(status_code=400, detail="Cannot delete semester with assigned students.")
    db.delete(sem)
    db.commit()
    return {"message": "Semester deleted."}


@router.get("/sections")
def list_sections(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [
        {"id": sec.id, "name": sec.name}
        for sec in db.query(Section).order_by(Section.name.asc()).all()
    ]


@router.post("/sections", status_code=status.HTTP_201_CREATED)
def create_section(
    payload: SectionCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    name = payload.name.strip().upper()
    if db.query(Section).filter(Section.name == name).first():
        raise HTTPException(status_code=409, detail="Section already exists.")
    sec = Section(name=name)
    db.add(sec)
    db.flush()
    log_activity(db, admin, "SECTION_CREATED", "section", str(sec.id), f"Created section {name}")
    db.commit()
    return {"id": sec.id, "name": sec.name}


@router.delete("/sections/{section_id}")
def delete_section(section_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sec = db.query(Section).filter(Section.id == section_id).first()
    if not sec:
        raise HTTPException(status_code=404, detail="Section not found.")
    if db.query(Student).filter(Student.section_id == section_id).first():
        raise HTTPException(status_code=400, detail="Cannot delete section with assigned students.")
    db.delete(sec)
    db.commit()
    return {"message": "Section deleted."}


# -------------------- CLASSES & SUBJECTS --------------------

@router.get("/classes")
def list_classes(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    classes = db.query(ClassRoom).order_by(ClassRoom.name.asc()).all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "branch_id": c.branch_id,
            "branch_name": c.branch.name if c.branch else "",
            "branch_code": c.branch.code if c.branch else "",
            "semester_id": c.semester_id,
            "semester_name": c.semester.name if c.semester else "",
            "semester_number": c.semester.number if c.semester else 0,
            "section_id": c.section_id,
            "section_name": c.section.name if c.section else "",
            "academic_year": c.academic_year,
            "student_count": len(c.student_enrollments),
            "teacher_count": len({a.teacher_id for a in c.teacher_assignments}),
        }
        for c in classes
    ]


@router.post("/classes", status_code=status.HTTP_201_CREATED)
def create_class(
    payload: ClassCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    branch = db.query(Branch).filter(Branch.id == payload.branch_id).first()
    sem = db.query(Semester).filter(Semester.id == payload.semester_id).first()
    sec = db.query(Section).filter(Section.id == payload.section_id).first()
    if not (branch and sem and sec):
        raise HTTPException(status_code=404, detail="Invalid Branch, Semester, or Section.")

    existing = (
        db.query(ClassRoom)
        .filter(
            ClassRoom.branch_id == branch.id,
            ClassRoom.semester_id == sem.id,
            ClassRoom.section_id == sec.id,
            ClassRoom.academic_year == payload.academic_year.strip(),
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="This class already exists for the selected academic year.")

    class_name = (
        payload.name.strip()
        if payload.name and payload.name.strip()
        else f"{branch.code} - Sem {sem.number} - Sec {sec.name}"
    )
    if db.query(ClassRoom).filter(ClassRoom.name == class_name).first():
        class_name = f"{class_name} ({payload.academic_year.strip()})"

    cls = ClassRoom(
        name=class_name,
        branch_id=branch.id,
        semester_id=sem.id,
        section_id=sec.id,
        academic_year=payload.academic_year.strip(),
    )
    db.add(cls)
    db.flush()

    # Auto-enroll matching students
    matching_students = (
        db.query(Student)
        .filter(
            Student.branch_id == branch.id,
            Student.semester_id == sem.id,
            Student.section_id == sec.id,
        )
        .all()
    )
    for st in matching_students:
        db.add(StudentEnrollment(student_id=st.id, class_id=cls.id))

    log_activity(db, admin, "CLASS_CREATED", "class", str(cls.id), f"Created class {cls.name}")
    db.commit()
    return {"id": cls.id, "name": cls.name, "academic_year": cls.academic_year}


@router.put("/classes/{class_id}")
def update_class(
    class_id: int,
    payload: ClassUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cls = db.query(ClassRoom).filter(ClassRoom.id == class_id).first()
    if not cls:
        raise HTTPException(status_code=404, detail="Class not found.")
    if payload.name:
        cls.name = payload.name.strip()
    if payload.branch_id:
        cls.branch_id = payload.branch_id
    if payload.semester_id:
        cls.semester_id = payload.semester_id
    if payload.section_id:
        cls.section_id = payload.section_id
    if payload.academic_year:
        cls.academic_year = payload.academic_year.strip()
    db.commit()
    return {"id": cls.id, "name": cls.name}


@router.delete("/classes/{class_id}")
def delete_class(class_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    cls = db.query(ClassRoom).filter(ClassRoom.id == class_id).first()
    if not cls:
        raise HTTPException(status_code=404, detail="Class not found.")
    name = cls.name
    db.delete(cls)
    log_activity(db, admin, "CLASS_DELETED", "class", str(class_id), f"Deleted class {name}")
    db.commit()
    return {"message": "Class deleted."}


@router.get("/subjects")
def list_subjects(
    branch_id: Optional[int] = None,
    semester_id: Optional[int] = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(Subject)
    if branch_id:
        q = q.filter(Subject.branch_id == branch_id)
    if semester_id:
        q = q.filter(Subject.semester_id == semester_id)
    return [
        {
            "id": s.id,
            "code": s.code,
            "name": s.name,
            "branch_id": s.branch_id,
            "branch_code": s.branch.code if s.branch else "",
            "branch_name": s.branch.name if s.branch else "",
            "semester_id": s.semester_id,
            "semester_name": s.semester.name if s.semester else "",
            "credits": s.credits,
        }
        for s in q.order_by(Subject.code.asc()).all()
    ]


@router.post("/subjects", status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    code = payload.code.strip().upper()
    if db.query(Subject).filter(Subject.code == code).first():
        raise HTTPException(status_code=409, detail="Subject code already exists.")
    subj = Subject(
        code=code,
        name=payload.name.strip(),
        branch_id=payload.branch_id,
        semester_id=payload.semester_id,
        credits=payload.credits,
    )
    db.add(subj)
    db.flush()
    log_activity(db, admin, "SUBJECT_CREATED", "subject", str(subj.id), f"Created subject {code} - {subj.name}")
    db.commit()
    return {"id": subj.id, "code": subj.code, "name": subj.name}


@router.put("/subjects/{subject_id}")
def update_subject(
    subject_id: int,
    payload: SubjectUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    subj = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found.")
    if payload.code:
        subj.code = payload.code.strip().upper()
    if payload.name:
        subj.name = payload.name.strip()
    if payload.branch_id:
        subj.branch_id = payload.branch_id
    if payload.semester_id:
        subj.semester_id = payload.semester_id
    if payload.credits is not None:
        subj.credits = payload.credits
    db.commit()
    return {"id": subj.id, "code": subj.code, "name": subj.name}


@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    subj = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found.")
    code = subj.code
    db.delete(subj)
    log_activity(db, admin, "SUBJECT_DELETED", "subject", str(subject_id), f"Deleted subject {code}")
    db.commit()
    return {"message": "Subject deleted."}


# -------------------- TEACHERS & APPROVALS --------------------

@router.get("/teachers")
def list_teachers(
    search: Optional[str] = None,
    approval_status: Optional[str] = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(Teacher).join(User, Teacher.user_id == User.id)
    if approval_status:
        q = q.filter(User.approval_status == approval_status)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                User.full_name.ilike(term),
                User.email.ilike(term),
                Teacher.employee_id.ilike(term),
                Teacher.department.ilike(term),
            )
        )
    teachers = q.order_by(User.created_at.desc()).all()
    return [
        {
            "id": t.id,
            "user_id": t.user_id,
            "full_name": t.user.full_name,
            "email": t.user.email,
            "phone": t.user.phone,
            "employee_id": t.employee_id,
            "department": t.department,
            "designation": t.designation,
            "approval_status": t.user.approval_status,
            "is_active": t.user.is_active,
            "assignments": [
                {
                    "id": a.id,
                    "class_id": a.class_id,
                    "class_name": a.classroom.name if a.classroom else "",
                    "subject_id": a.subject_id,
                    "subject_code": a.subject.code if a.subject else "",
                    "subject_name": a.subject.name if a.subject else "",
                }
                for a in t.assignments
            ],
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }
        for t in teachers
    ]


@router.get("/teachers/{teacher_id}")
def get_teacher_profile(
    teacher_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    t = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Teacher not found.")
    sessions = (
        db.query(func.count(func.distinct(Attendance.date)))
        .filter(Attendance.teacher_id == t.id)
        .scalar()
        or 0
    )
    records_marked = (
        db.query(func.count(Attendance.id))
        .filter(Attendance.teacher_id == t.id)
        .scalar()
        or 0
    )
    return {
        "id": t.id,
        "user_id": t.user_id,
        "full_name": t.user.full_name,
        "email": t.user.email,
        "phone": t.user.phone,
        "employee_id": t.employee_id,
        "department": t.department,
        "designation": t.designation,
        "approval_status": t.user.approval_status,
        "is_active": t.user.is_active,
        "sessions_conducted": sessions,
        "records_marked": records_marked,
        "assignments": [
            {
                "id": a.id,
                "class_id": a.class_id,
                "class_name": a.classroom.name if a.classroom else "",
                "subject_id": a.subject_id,
                "subject_code": a.subject.code if a.subject else "",
                "subject_name": a.subject.name if a.subject else "",
            }
            for a in t.assignments
        ],
    }


@router.post("/teachers", status_code=status.HTTP_201_CREATED)
def create_teacher(
    payload: AdminCreateTeacher, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email already exists.")
    if db.query(Teacher).filter(Teacher.employee_id == payload.employee_id.strip()).first():
        raise HTTPException(status_code=409, detail="Employee ID already exists.")

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role="teacher",
        approval_status="approved",
        is_active=True,
    )
    db.add(user)
    db.flush()

    teacher = Teacher(
        user_id=user.id,
        employee_id=payload.employee_id.strip(),
        department=payload.department.strip(),
        designation=payload.designation or "Assistant Professor",
    )
    db.add(teacher)
    db.flush()
    log_activity(db, admin, "TEACHER_CREATED", "teacher", str(teacher.id), f"Added teacher {user.full_name}")
    db.commit()
    return {"id": teacher.id, "user_id": user.id, "full_name": user.full_name}


@router.put("/teachers/{teacher_id}")
def update_teacher(
    teacher_id: int,
    payload: AdminUpdateTeacher,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    t = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Teacher not found.")
    if payload.full_name:
        t.user.full_name = payload.full_name.strip()
    if payload.email:
        new_email = payload.email.strip().lower()
        clash = db.query(User).filter(User.email == new_email, User.id != t.user_id).first()
        if clash:
            raise HTTPException(status_code=409, detail="Email already in use.")
        t.user.email = new_email
    if payload.phone is not None:
        t.user.phone = payload.phone
    if payload.employee_id:
        t.employee_id = payload.employee_id.strip()
    if payload.department:
        t.department = payload.department.strip()
    if payload.designation is not None:
        t.designation = payload.designation
    if payload.is_active is not None:
        t.user.is_active = payload.is_active
    if payload.password:
        t.user.password_hash = hash_password(payload.password)
    log_activity(db, admin, "TEACHER_UPDATED", "teacher", str(t.id), f"Updated teacher {t.user.full_name}")
    db.commit()
    return {"message": "Teacher updated."}


@router.delete("/teachers/{teacher_id}")
def delete_teacher(teacher_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    t = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Teacher not found.")
    name = t.user.full_name if t.user else t.employee_id
    user = t.user
    db.delete(t)
    if user:
        db.delete(user)
    log_activity(db, admin, "TEACHER_DELETED", "teacher", str(teacher_id), f"Deleted teacher {name}")
    db.commit()
    return {"message": "Teacher deleted."}


@router.post("/teachers/{teacher_id}/approve")
def approve_teacher(teacher_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    t = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Teacher not found.")
    t.user.approval_status = "approved"
    t.user.is_active = True
    create_notification(
        db=db,
        user_id=t.user_id,
        title="Teacher Registration Approved",
        message="Your teacher account has been approved by the Administrator. You can now sign in and manage attendance.",
        category="teacher_approval",
    )
    log_activity(db, admin, "TEACHER_APPROVED", "teacher", str(t.id), f"Approved teacher {t.user.full_name}")
    db.commit()
    return {"message": "Teacher approved successfully."}


@router.post("/teachers/{teacher_id}/reject")
def reject_teacher(
    teacher_id: int,
    payload: RejectionReason = RejectionReason(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    t = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Teacher not found.")
    t.user.approval_status = "rejected"
    t.user.is_active = False
    create_notification(
        db=db,
        user_id=t.user_id,
        title="Teacher Registration Rejected",
        message=f"Your teacher registration was rejected. Reason: {payload.reason}",
        category="teacher_rejection",
    )
    log_activity(db, admin, "TEACHER_REJECTED", "teacher", str(t.id), f"Rejected teacher {t.user.full_name}")
    db.commit()
    return {"message": "Teacher registration rejected."}


@router.post("/teachers/{teacher_id}/toggle-active")
def toggle_teacher_active(teacher_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    t = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Teacher not found.")
    t.user.is_active = not t.user.is_active
    state = "activated" if t.user.is_active else "deactivated"
    log_activity(db, admin, f"TEACHER_{state.upper()}", "teacher", str(t.id), f"{state.title()} {t.user.full_name}")
    db.commit()
    return {"is_active": t.user.is_active, "message": f"Teacher {state}."}


# -------------------- TEACHER ASSIGNMENTS --------------------

@router.get("/assignments")
def list_assignments(
    teacher_id: Optional[int] = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(TeacherAssignment)
    if teacher_id:
        q = q.filter(TeacherAssignment.teacher_id == teacher_id)
    return [
        {
            "id": a.id,
            "teacher_id": a.teacher_id,
            "teacher_name": a.teacher.user.full_name if a.teacher and a.teacher.user else "",
            "employee_id": a.teacher.employee_id if a.teacher else "",
            "class_id": a.class_id,
            "class_name": a.classroom.name if a.classroom else "",
            "subject_id": a.subject_id,
            "subject_code": a.subject.code if a.subject else "",
            "subject_name": a.subject.name if a.subject else "",
        }
        for a in q.all()
    ]


@router.post("/assignments", status_code=status.HTTP_201_CREATED)
def create_assignment(
    payload: TeacherAssignmentCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    t = db.query(Teacher).filter(Teacher.id == payload.teacher_id).first()
    cls = db.query(ClassRoom).filter(ClassRoom.id == payload.class_id).first()
    subj = db.query(Subject).filter(Subject.id == payload.subject_id).first()
    if not (t and cls and subj):
        raise HTTPException(status_code=404, detail="Teacher, Class, or Subject not found.")

    existing = (
        db.query(TeacherAssignment)
        .filter(
            TeacherAssignment.teacher_id == t.id,
            TeacherAssignment.class_id == cls.id,
            TeacherAssignment.subject_id == subj.id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="This class and subject is already assigned to this teacher.")

    assign = TeacherAssignment(teacher_id=t.id, class_id=cls.id, subject_id=subj.id)
    db.add(assign)
    db.flush()
    log_activity(
        db,
        admin,
        "TEACHER_ASSIGNED",
        "teacher_assignment",
        str(assign.id),
        f"Assigned {t.user.full_name} -> {cls.name} ({subj.code})",
    )
    db.commit()
    return {"id": assign.id, "message": "Teacher assigned to class and subject."}


@router.delete("/assignments/{assignment_id}")
def delete_assignment(assignment_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assign = db.query(TeacherAssignment).filter(TeacherAssignment.id == assignment_id).first()
    if not assign:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    db.delete(assign)
    log_activity(db, admin, "ASSIGNMENT_REMOVED", "teacher_assignment", str(assignment_id), "Removed teacher assignment")
    db.commit()
    return {"message": "Assignment removed."}


# -------------------- STUDENTS, APPROVALS, ENROLLMENTS, EXCEL --------------------

@router.get("/students")
def list_students(
    search: Optional[str] = None,
    branch_id: Optional[int] = None,
    semester_id: Optional[int] = None,
    section_id: Optional[int] = None,
    approval_status: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=200),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(Student).outerjoin(User, Student.user_id == User.id)
    if branch_id:
        q = q.filter(Student.branch_id == branch_id)
    if semester_id:
        q = q.filter(Student.semester_id == semester_id)
    if section_id:
        q = q.filter(Student.section_id == section_id)
    if approval_status:
        if approval_status == "unclaimed":
            q = q.filter(Student.user_id.is_(None))
        else:
            q = q.filter(User.approval_status == approval_status)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Student.full_name.ilike(term),
                Student.enrollment_number.ilike(term),
                Student.roll_number.ilike(term),
                Student.email.ilike(term),
            )
        )

    total = q.count()
    items = (
        q.order_by(Student.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    threshold, near_margin = get_threshold_settings(db)
    results = []
    for s in items:
        att_total = db.query(func.count(Attendance.id)).filter(Attendance.student_id == s.id).scalar() or 0
        att_pres = (
            db.query(func.count(Attendance.id))
            .filter(Attendance.student_id == s.id, Attendance.status == "present")
            .scalar()
            or 0
        )
        metrics = compute_attendance_metrics(att_pres, att_total, threshold, near_margin)
        results.append(
            {
                "id": s.id,
                "user_id": s.user_id,
                "full_name": s.full_name,
                "enrollment_number": s.enrollment_number,
                "roll_number": s.roll_number,
                "email": s.email,
                "phone": s.phone,
                "branch_id": s.branch_id,
                "branch_code": s.branch.code if s.branch else "",
                "branch_name": s.branch.name if s.branch else "",
                "semester_id": s.semester_id,
                "semester_number": s.semester.number if s.semester else 0,
                "semester_name": s.semester.name if s.semester else "",
                "section_id": s.section_id,
                "section_name": s.section.name if s.section else "",
                "classes": [
                    {"id": e.class_id, "name": e.classroom.name if e.classroom else ""}
                    for e in s.enrollments
                ],
                "is_verified": s.is_verified,
                "approval_status": s.user.approval_status if s.user else "unclaimed",
                "is_active": s.user.is_active if s.user else True,
                "attendance_percentage": metrics["percentage"],
                "attendance_indicator": metrics["indicator"],
            }
        )

    return {"items": results, "total": total, "page": page, "page_size": page_size}


@router.get("/students/export")
def export_students(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    students = db.query(Student).order_by(Student.enrollment_number.asc()).all()
    xlsx_bytes = export_students_excel(students)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="students_export.xlsx"'},
    )


@router.post("/students/import")
async def import_students(
    file: UploadFile = File(...),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Please upload a valid .xlsx Excel file.")
    content = await file.read()
    summary = import_students_excel(content, db)
    log_activity(
        db,
        admin,
        "STUDENTS_EXCEL_IMPORT",
        "student",
        details=f"Imported {summary['imported']}, skipped {summary['skipped']}",
    )
    db.commit()
    return summary


@router.get("/students/{student_id}")
def get_student_profile(
    student_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")
    threshold, near_margin = get_threshold_settings(db)
    att_rows = db.query(Attendance).filter(Attendance.student_id == s.id).all()
    total = len(att_rows)
    present = sum(1 for a in att_rows if a.status == "present")
    overall = compute_attendance_metrics(present, total, threshold, near_margin)
    return {
        "id": s.id,
        "user_id": s.user_id,
        "full_name": s.full_name,
        "enrollment_number": s.enrollment_number,
        "roll_number": s.roll_number,
        "email": s.email,
        "phone": s.phone,
        "branch_name": s.branch.name if s.branch else "",
        "semester_name": s.semester.name if s.semester else "",
        "section_name": s.section.name if s.section else "",
        "is_verified": s.is_verified,
        "approval_status": s.user.approval_status if s.user else "unclaimed",
        "is_active": s.user.is_active if s.user else True,
        "overall": overall,
    }


def _resolve_or_create_cohort(db: Session, payload: AdminCreateStudent) -> tuple[int, int, int]:
    b_id = payload.branch_id
    if not b_id and payload.branch:
        bt = payload.branch.strip()
        b = (
            db.query(Branch)
            .filter(or_(func.lower(Branch.code) == bt.lower(), func.lower(Branch.name) == bt.lower()))
            .first()
        )
        if not b:
            code = re.sub(r"[^A-Za-z0-9]", "", bt).upper()[:12] or bt.upper()[:12]
            b = Branch(name=bt, code=code)
            db.add(b)
            db.flush()
        b_id = b.id

    s_id = payload.semester_id
    if not s_id and payload.semester:
        st = payload.semester.strip()
        digits = re.search(r"\d+", st)
        if not digits:
            raise HTTPException(status_code=400, detail="Semester must include a number (e.g., 1 to 8).")
        sem_num = int(digits.group(0))
        sem = db.query(Semester).filter(Semester.number == sem_num).first()
        if not sem:
            sem = Semester(name=f"Semester {sem_num}", number=sem_num)
            db.add(sem)
            db.flush()
        s_id = sem.id

    sec_id = payload.section_id
    if not sec_id and payload.section:
        sect = payload.section.strip().upper()
        sec = db.query(Section).filter(func.lower(Section.name) == sect.lower()).first()
        if not sec:
            sec = Section(name=sect)
            db.add(sec)
            db.flush()
        sec_id = sec.id

    if not (b_id and s_id and sec_id):
        raise HTTPException(status_code=400, detail="Branch, Semester, and Section are required.")
    return b_id, s_id, sec_id


@router.post("/students", status_code=status.HTTP_201_CREATED)
def create_student(
    payload: AdminCreateStudent, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    enrollment_no = payload.enrollment_number.strip()
    roll_no = payload.roll_number.strip()
    if payload.email:
        email = payload.email.strip().lower()
    else:
        slug = re.sub(r"[^a-z0-9._-]", "", enrollment_no.lower()) or "student"
        email = f"{slug}@student.smartattendance.edu"

    branch_id, semester_id, section_id = _resolve_or_create_cohort(db, payload)

    if db.query(Student).filter(func.lower(Student.enrollment_number) == enrollment_no.lower()).first():
        raise HTTPException(status_code=409, detail="Enrollment number already exists.")

    if (
        db.query(Student)
        .filter(
            Student.branch_id == branch_id,
            Student.semester_id == semester_id,
            Student.section_id == section_id,
            Student.roll_number == roll_no,
        )
        .first()
    ):
        raise HTTPException(
            status_code=409,
            detail="Conflicting roll number in the selected Branch, Semester, and Section.",
        )

    user_id = None
    is_verified = False
    if payload.create_login_account:
        if not payload.password:
            raise HTTPException(status_code=400, detail="Password is required when creating a login account.")
        if db.query(User).filter(User.email == email).first():
            raise HTTPException(status_code=409, detail="A user with this email already exists.")
        user = User(
            full_name=payload.full_name.strip(),
            email=email,
            phone=payload.phone,
            password_hash=hash_password(payload.password),
            role="student",
            approval_status="approved",
            is_active=True,
        )
        db.add(user)
        db.flush()
        user_id = user.id
        is_verified = True

    student = Student(
        user_id=user_id,
        full_name=payload.full_name.strip(),
        enrollment_number=enrollment_no,
        roll_number=roll_no,
        email=email,
        phone=payload.phone,
        branch_id=branch_id,
        semester_id=semester_id,
        section_id=section_id,
        is_verified=is_verified,
    )
    db.add(student)
    db.flush()
    _sync_student_class_enrollment(db, student, payload.class_id)
    log_activity(db, admin, "STUDENT_CREATED", "student", str(student.id), f"Added student {student.full_name} ({enrollment_no})")
    db.commit()
    return {"id": student.id, "enrollment_number": student.enrollment_number, "full_name": student.full_name}


@router.put("/students/{student_id}")
def update_student(
    student_id: int,
    payload: AdminUpdateStudent,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")

    new_enr = payload.enrollment_number.strip() if payload.enrollment_number else s.enrollment_number
    new_roll = payload.roll_number.strip() if payload.roll_number else s.roll_number
    new_b = payload.branch_id or s.branch_id
    new_sem = payload.semester_id or s.semester_id
    new_sec = payload.section_id or s.section_id

    if (
        db.query(Student)
        .filter(Student.enrollment_number == new_enr, Student.id != s.id)
        .first()
    ):
        raise HTTPException(status_code=409, detail="Enrollment number already exists.")

    if (
        db.query(Student)
        .filter(
            Student.branch_id == new_b,
            Student.semester_id == new_sem,
            Student.section_id == new_sec,
            Student.roll_number == new_roll,
            Student.id != s.id,
        )
        .first()
    ):
        raise HTTPException(status_code=409, detail="Conflicting roll number in target Branch/Semester/Section.")

    if payload.full_name:
        s.full_name = payload.full_name.strip()
        if s.user:
            s.user.full_name = s.full_name
    if payload.email:
        s.email = payload.email.strip().lower()
        if s.user:
            s.user.email = s.email
    if payload.phone is not None:
        s.phone = payload.phone
        if s.user:
            s.user.phone = payload.phone

    s.enrollment_number = new_enr
    s.roll_number = new_roll
    s.branch_id = new_b
    s.semester_id = new_sem
    s.section_id = new_sec

    if payload.is_active is not None and s.user:
        s.user.is_active = payload.is_active
    if payload.password and s.user:
        s.user.password_hash = hash_password(payload.password)

    if payload.class_id:
        _sync_student_class_enrollment(db, s, payload.class_id)

    log_activity(db, admin, "STUDENT_UPDATED", "student", str(s.id), f"Updated student {s.full_name}")
    db.commit()
    return {"message": "Student updated."}


@router.delete("/students/{student_id}")
def delete_student(student_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found.")
    user = s.user
    name = s.full_name
    db.delete(s)
    if user:
        db.delete(user)
    log_activity(db, admin, "STUDENT_DELETED", "student", str(student_id), f"Deleted student {name}")
    db.commit()
    return {"message": "Student deleted."}


@router.post("/students/{student_id}/approve")
def approve_student(student_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s or not s.user:
        raise HTTPException(status_code=400, detail="Student has not registered a user account yet.")
    s.user.approval_status = "approved"
    s.user.is_active = True
    s.is_verified = True
    _sync_student_class_enrollment(db, s)
    create_notification(
        db=db,
        user_id=s.user_id,
        title="Student Registration Approved",
        message="Your student account has been verified and approved by the Administrator. You can now access your attendance dashboard.",
        category="student_approval",
    )
    log_activity(db, admin, "STUDENT_APPROVED", "student", str(s.id), f"Approved student {s.full_name}")
    db.commit()
    return {"message": "Student approved successfully."}


@router.post("/students/{student_id}/reject")
def reject_student(
    student_id: int,
    payload: RejectionReason = RejectionReason(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s or not s.user:
        raise HTTPException(status_code=400, detail="Student has not registered a user account yet.")
    s.user.approval_status = "rejected"
    s.user.is_active = False
    log_activity(db, admin, "STUDENT_REJECTED", "student", str(s.id), f"Rejected student {s.full_name}: {payload.reason}")
    db.commit()
    return {"message": "Student registration rejected."}


@router.post("/students/{student_id}/toggle-active")
def toggle_student_active(student_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = db.query(Student).filter(Student.id == student_id).first()
    if not s or not s.user:
        raise HTTPException(status_code=400, detail="Student has no login account to toggle.")
    s.user.is_active = not s.user.is_active
    state = "activated" if s.user.is_active else "deactivated"
    log_activity(db, admin, f"STUDENT_{state.upper()}", "student", str(s.id), f"{state.title()} {s.full_name}")
    db.commit()
    return {"is_active": s.user.is_active, "message": f"Student {state}."}


@router.post("/enrollments", status_code=status.HTTP_201_CREATED)
def enroll_student(
    payload: StudentEnrollmentCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(Student).filter(Student.id == payload.student_id).first()
    cls = db.query(ClassRoom).filter(ClassRoom.id == payload.class_id).first()
    if not (s and cls):
        raise HTTPException(status_code=404, detail="Student or Class not found.")
    exists = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == s.id, StudentEnrollment.class_id == cls.id)
        .first()
    )
    if exists:
        raise HTTPException(status_code=409, detail="Student is already enrolled in this class.")
    db.add(StudentEnrollment(student_id=s.id, class_id=cls.id))
    log_activity(db, admin, "STUDENT_ENROLLED", "student_enrollment", str(s.id), f"Enrolled {s.full_name} in {cls.name}")
    db.commit()
    return {"message": "Student enrolled in class."}


@router.post("/enrollments/bulk", status_code=status.HTTP_201_CREATED)
def bulk_enroll_students(
    payload: BulkStudentEnrollmentCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cls = db.query(ClassRoom).filter(ClassRoom.id == payload.class_id).first()
    if not cls:
        raise HTTPException(status_code=404, detail="Class not found.")
    added = 0
    for sid in payload.student_ids:
        exists = (
            db.query(StudentEnrollment)
            .filter(StudentEnrollment.student_id == sid, StudentEnrollment.class_id == cls.id)
            .first()
        )
        if not exists:
            db.add(StudentEnrollment(student_id=sid, class_id=cls.id))
            added += 1
    log_activity(db, admin, "BULK_ENROLLMENT", "class", str(cls.id), f"Enrolled {added} students into {cls.name}")
    db.commit()
    return {"enrolled": added, "message": f"Enrolled {added} student(s) into {cls.name}."}


# -------------------- VIEW ALL ATTENDANCE --------------------

@router.get("/attendance")
def view_all_attendance(
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    status_filter: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Attendance, Student, ClassRoom, Subject, Teacher, User)
        .join(Student, Attendance.student_id == Student.id)
        .join(ClassRoom, Attendance.class_id == ClassRoom.id)
        .join(Subject, Attendance.subject_id == Subject.id)
        .outerjoin(Teacher, Attendance.teacher_id == Teacher.id)
        .outerjoin(User, Teacher.user_id == User.id)
    )
    if class_id:
        q = q.filter(Attendance.class_id == class_id)
    if subject_id:
        q = q.filter(Attendance.subject_id == subject_id)
    if start_date:
        q = q.filter(Attendance.date >= start_date)
    if end_date:
        q = q.filter(Attendance.date <= end_date)
    if status_filter in ("present", "absent"):
        q = q.filter(Attendance.status == status_filter)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Student.full_name.ilike(term),
                Student.enrollment_number.ilike(term),
                Student.roll_number.ilike(term),
            )
        )

    total = q.count()
    rows = (
        q.order_by(Attendance.date.desc(), Attendance.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": att.id,
                "date": att.date.isoformat(),
                "student_id": stu.id,
                "student_name": stu.full_name,
                "enrollment_number": stu.enrollment_number,
                "roll_number": stu.roll_number,
                "class_name": cls.name,
                "subject_name": f"{subj.code} - {subj.name}",
                "teacher_name": t_user.full_name if t_user else "Admin",
                "status": att.status,
                "remarks": att.remarks,
            }
            for att, stu, cls, subj, _t, t_user in rows
        ],
    }


# -------------------- HOLIDAYS --------------------

@router.get("/holidays")
def list_holidays(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [
        {
            "id": h.id,
            "date": h.date.isoformat(),
            "title": h.title,
            "description": h.description,
        }
        for h in db.query(Holiday).order_by(Holiday.date.asc()).all()
    ]


@router.post("/holidays", status_code=status.HTTP_201_CREATED)
def create_holiday(
    payload: HolidayCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    if db.query(Holiday).filter(Holiday.date == payload.date).first():
        raise HTTPException(status_code=409, detail="A holiday already exists on this date.")
    h = Holiday(date=payload.date, title=payload.title.strip(), description=payload.description)
    db.add(h)
    db.flush()
    log_activity(db, admin, "HOLIDAY_ADDED", "holiday", str(h.id), f"Added holiday {h.title} on {h.date}")
    db.commit()
    return {"id": h.id, "date": h.date.isoformat(), "title": h.title}


@router.delete("/holidays/{holiday_id}")
def delete_holiday(holiday_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    h = db.query(Holiday).filter(Holiday.id == holiday_id).first()
    if not h:
        raise HTTPException(status_code=404, detail="Holiday not found.")
    db.delete(h)
    db.commit()
    return {"message": "Holiday deleted."}


# -------------------- ACTIVITY LOGS & SETTINGS --------------------

@router.get("/logs")
def list_activity_logs(
    search: Optional[str] = None,
    role: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(ActivityLog)
    if role:
        q = q.filter(ActivityLog.actor_role == role)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                ActivityLog.actor_name.ilike(term),
                ActivityLog.action.ilike(term),
                ActivityLog.details.ilike(term),
            )
        )
    total = q.count()
    items = (
        q.order_by(ActivityLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": l.id,
                "actor_name": l.actor_name,
                "actor_role": l.actor_role,
                "action": l.action,
                "entity_type": l.entity_type,
                "entity_id": l.entity_id,
                "details": l.details,
                "ip_address": l.ip_address,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in items
        ],
    }


@router.get("/settings")
def get_system_settings(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(SystemSetting).all()
    return {r.key: r.value for r in rows}


@router.put("/settings")
def update_system_settings(
    payload: SettingsUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    updates = {
        "attendance_threshold": str(payload.attendance_threshold)
        if payload.attendance_threshold is not None
        else None,
        "near_threshold_margin": str(payload.near_threshold_margin)
        if payload.near_threshold_margin is not None
        else None,
        "institution_name": payload.institution_name.strip()
        if payload.institution_name
        else None,
        "academic_year": payload.academic_year.strip() if payload.academic_year else None,
    }
    for k, v in updates.items():
        if v is not None:
            row = db.query(SystemSetting).filter(SystemSetting.key == k).first()
            if row:
                row.value = v
            else:
                db.add(SystemSetting(key=k, value=v))
    log_activity(db, admin, "SETTINGS_UPDATED", "system_setting", details="Updated system settings")
    db.commit()
    return {r.key: r.value for r in db.query(SystemSetting).all()}
