from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.dependencies import require_student
from app.database.session import get_db
from app.models import Attendance, ClassRoom, Holiday, Student, Subject
from app.services.attendance_calc import compute_attendance_metrics
from app.services.audit import get_threshold_settings

router = APIRouter(prefix="/api/student", tags=["Student"])


@router.get("/dashboard")
def student_dashboard(
    student: Student = Depends(require_student),
    db: Session = Depends(get_db),
):
    threshold, near_margin = get_threshold_settings(db)
    records = (
        db.query(Attendance, Subject, ClassRoom)
        .join(Subject, Attendance.subject_id == Subject.id)
        .join(ClassRoom, Attendance.class_id == ClassRoom.id)
        .filter(Attendance.student_id == student.id)
        .order_by(Attendance.date.desc())
        .all()
    )

    total_classes = len(records)
    present_days = sum(1 for att, *_ in records if att.status == "present")
    overall = compute_attendance_metrics(present_days, total_classes, threshold, near_margin)

    # Subject-wise breakdown
    subj_map: dict[int, dict] = {}
    for att, subj, _cls in records:
        if subj.id not in subj_map:
            subj_map[subj.id] = {
                "subject_id": subj.id,
                "subject_code": subj.code,
                "subject_name": subj.name,
                "credits": subj.credits,
                "present": 0,
                "total": 0,
            }
        subj_map[subj.id]["total"] += 1
        if att.status == "present":
            subj_map[subj.id]["present"] += 1

    subject_wise = []
    for item in subj_map.values():
        m = compute_attendance_metrics(item["present"], item["total"], threshold, near_margin)
        subject_wise.append(
            {
                "subject_id": item["subject_id"],
                "subject_code": item["subject_code"],
                "subject_name": item["subject_name"],
                "credits": item["credits"],
                **m,
            }
        )
    subject_wise.sort(key=lambda x: x["subject_code"])

    # Monthly attendance (last 6 months)
    today = date.today()
    monthly_map: dict[str, dict] = {}
    for i in range(5, -1, -1):
        ref = (today.replace(day=1) - timedelta(days=i * 28)).replace(day=1)
        k = ref.strftime("%Y-%m")
        if k not in monthly_map:
            monthly_map[k] = {"month": k, "label": ref.strftime("%b %Y"), "present": 0, "absent": 0}
    for att, *_ in records:
        k = att.date.strftime("%Y-%m")
        if k in monthly_map:
            monthly_map[k][att.status] += 1

    monthly_attendance = []
    for k, val in sorted(monthly_map.items()):
        tot = val["present"] + val["absent"]
        m = compute_attendance_metrics(val["present"], tot, threshold, near_margin)
        monthly_attendance.append({"month": k, "label": val["label"], **m})

    recent_history = [
        {
            "date": att.date.isoformat(),
            "subject_code": subj.code,
            "subject_name": subj.name,
            "class_name": cls.name,
            "status": att.status,
            "remarks": att.remarks,
        }
        for att, subj, cls in records[:10]
    ]

    return {
        "student": {
            "id": student.id,
            "full_name": student.full_name,
            "enrollment_number": student.enrollment_number,
            "roll_number": student.roll_number,
            "email": student.email,
            "phone": student.phone,
            "branch_name": student.branch.name if student.branch else "",
            "branch_code": student.branch.code if student.branch else "",
            "semester_name": student.semester.name if student.semester else "",
            "section_name": student.section.name if student.section else "",
        },
        "overall": overall,
        "subject_wise": subject_wise,
        "monthly_attendance": monthly_attendance,
        "recent_history": recent_history,
    }


@router.get("/attendance")
def student_attendance_history(
    subject_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    student: Student = Depends(require_student),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Attendance, Subject, ClassRoom)
        .join(Subject, Attendance.subject_id == Subject.id)
        .join(ClassRoom, Attendance.class_id == ClassRoom.id)
        .filter(Attendance.student_id == student.id)
    )
    if subject_id:
        q = q.filter(Attendance.subject_id == subject_id)
    if status_filter in ("present", "absent"):
        q = q.filter(Attendance.status == status_filter)
    if start_date:
        q = q.filter(Attendance.date >= start_date)
    if end_date:
        q = q.filter(Attendance.date <= end_date)

    total = q.count()
    rows = (
        q.order_by(Attendance.date.desc(), Subject.code.asc())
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
                "subject_id": subj.id,
                "subject_code": subj.code,
                "subject_name": subj.name,
                "class_name": cls.name,
                "status": att.status,
                "remarks": att.remarks,
            }
            for att, subj, cls in rows
        ],
    }


@router.get("/calendar")
def student_calendar(
    month: Optional[str] = Query(default=None, pattern="^\\d{4}-\\d{2}$"),
    student: Student = Depends(require_student),
    db: Session = Depends(get_db),
):
    today = date.today()
    if month:
        year_i, month_i = map(int, month.split("-"))
    else:
        year_i, month_i = today.year, today.month

    start_d = date(year_i, month_i, 1)
    if month_i == 12:
        end_d = date(year_i + 1, 1, 1)
    else:
        end_d = date(year_i, month_i + 1, 1)

    rows = (
        db.query(Attendance, Subject)
        .join(Subject, Attendance.subject_id == Subject.id)
        .filter(
            Attendance.student_id == student.id,
            Attendance.date >= start_d,
            Attendance.date < end_d,
        )
        .order_by(Attendance.date.asc())
        .all()
    )

    days: dict[str, dict] = {}
    for att, subj in rows:
        k = att.date.isoformat()
        if k not in days:
            days[k] = {"present": 0, "absent": 0, "entries": []}
        days[k][att.status] += 1
        days[k]["entries"].append(
            {
                "subject_code": subj.code,
                "subject_name": subj.name,
                "status": att.status,
            }
        )

    holidays = (
        db.query(Holiday)
        .filter(Holiday.date >= start_d, Holiday.date < end_d)
        .all()
    )

    return {
        "month": f"{year_i:04d}-{month_i:02d}",
        "days": days,
        "holidays": [
            {"date": h.date.isoformat(), "title": h.title, "description": h.description}
            for h in holidays
        ],
    }
