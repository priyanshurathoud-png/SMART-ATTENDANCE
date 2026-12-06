from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database.session import get_db
from app.models import Student, Teacher, TeacherAssignment, User
from app.services.reports import (
    build_report_data,
    generate_excel_report,
    generate_pdf_report,
)

router = APIRouter(prefix="/api/reports", tags=["Reports"])

VALID_REPORT_TYPES = {"daily", "weekly", "monthly", "student", "subject", "class", "teacher"}


def _resolve_scope(
    db: Session,
    current_user: User,
    report_type: str,
    student_id: Optional[int],
    teacher_id: Optional[int],
    class_id: Optional[int],
    subject_id: Optional[int],
) -> tuple[Optional[set[tuple[int, int]]], Optional[int], Optional[int]]:
    if report_type not in VALID_REPORT_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid report_type. Choose from {sorted(VALID_REPORT_TYPES)}.")

    if current_user.role == "admin":
        return None, student_id, teacher_id

    if current_user.role == "teacher":
        teacher = db.query(Teacher).filter(Teacher.user_id == current_user.id).first()
        if not teacher:
            raise HTTPException(status_code=403, detail="Teacher profile missing.")
        if teacher_id and teacher_id != teacher.id:
            raise HTTPException(status_code=403, detail="Cannot view another teacher's report.")
        assignments = (
            db.query(TeacherAssignment)
            .filter(TeacherAssignment.teacher_id == teacher.id)
            .all()
        )
        allowed_pairs = {(a.class_id, a.subject_id) for a in assignments}
        if class_id and subject_id and (class_id, subject_id) not in allowed_pairs:
            raise HTTPException(status_code=403, detail="Unauthorized class or subject for report.")
        if class_id and class_id not in {cid for cid, _ in allowed_pairs}:
            raise HTTPException(status_code=403, detail="Unauthorized class for report.")
        if subject_id and subject_id not in {sid for _, sid in allowed_pairs}:
            raise HTTPException(status_code=403, detail="Unauthorized subject for report.")
        forced_teacher = teacher.id if report_type == "teacher" else teacher_id
        return allowed_pairs, student_id, forced_teacher

    # student
    student = db.query(Student).filter(Student.user_id == current_user.id).first()
    if not student:
        raise HTTPException(status_code=403, detail="Student profile missing.")
    if student_id and student_id != student.id:
        raise HTTPException(status_code=403, detail="Students can only access their own attendance reports.")
    if report_type in ("teacher", "class"):
        raise HTTPException(status_code=403, detail="Students cannot access teacher or class-wide reports.")
    return None, student.id, None


@router.get("/data")
def get_report_json(
    report_type: str = Query("daily"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    student_id: Optional[int] = None,
    teacher_id: Optional[int] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_pairs, scoped_student, scoped_teacher = _resolve_scope(
        db, current_user, report_type, student_id, teacher_id, class_id, subject_id
    )
    return build_report_data(
        db=db,
        report_type=report_type,
        start_date=start_date,
        end_date=end_date,
        class_id=class_id,
        subject_id=subject_id,
        student_id=scoped_student,
        teacher_id=scoped_teacher,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        allowed_pairs=allowed_pairs,
    )


@router.get("/pdf")
def download_report_pdf(
    report_type: str = Query("daily"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    student_id: Optional[int] = None,
    teacher_id: Optional[int] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_pairs, scoped_student, scoped_teacher = _resolve_scope(
        db, current_user, report_type, student_id, teacher_id, class_id, subject_id
    )
    report = build_report_data(
        db=db,
        report_type=report_type,
        start_date=start_date,
        end_date=end_date,
        class_id=class_id,
        subject_id=subject_id,
        student_id=scoped_student,
        teacher_id=scoped_teacher,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        allowed_pairs=allowed_pairs,
    )
    pdf_bytes = generate_pdf_report(report)
    filename = f"smart_attendance_{report_type}_report.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/excel")
def download_report_excel(
    report_type: str = Query("daily"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    student_id: Optional[int] = None,
    teacher_id: Optional[int] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_pairs, scoped_student, scoped_teacher = _resolve_scope(
        db, current_user, report_type, student_id, teacher_id, class_id, subject_id
    )
    report = build_report_data(
        db=db,
        report_type=report_type,
        start_date=start_date,
        end_date=end_date,
        class_id=class_id,
        subject_id=subject_id,
        student_id=scoped_student,
        teacher_id=scoped_teacher,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        allowed_pairs=allowed_pairs,
    )
    xlsx_bytes = generate_excel_report(report)
    filename = f"smart_attendance_{report_type}_report.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
