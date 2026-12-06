from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.auth.dependencies import require_teacher
from app.database.session import get_db
from app.models import (
    Attendance,
    ClassRoom,
    Holiday,
    Student,
    StudentEnrollment,
    Subject,
    Teacher,
    TeacherAssignment,
)
from app.schemas.attendance import AttendanceBulkSubmit
from app.services.attendance_calc import (
    check_and_notify_low_attendance,
    compute_attendance_metrics,
)
from app.services.audit import create_notification, get_threshold_settings, log_activity

router = APIRouter(prefix="/api/teacher", tags=["Teacher"])


def _verify_assignment(db: Session, teacher_id: int, class_id: int, subject_id: int) -> TeacherAssignment:
    assignment = (
        db.query(TeacherAssignment)
        .filter(
            TeacherAssignment.teacher_id == teacher_id,
            TeacherAssignment.class_id == class_id,
            TeacherAssignment.subject_id == subject_id,
        )
        .first()
    )
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access or mark attendance for this class and subject.",
        )
    return assignment


def _verify_class_access(db: Session, teacher_id: int, class_id: int) -> None:
    exists = (
        db.query(TeacherAssignment)
        .filter(
            TeacherAssignment.teacher_id == teacher_id,
            TeacherAssignment.class_id == class_id,
        )
        .first()
    )
    if not exists:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this class.",
        )


@router.get("/dashboard")
def teacher_dashboard(
    teacher: Teacher = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    today = date.today()
    threshold, near_margin = get_threshold_settings(db)
    assignments = (
        db.query(TeacherAssignment)
        .filter(TeacherAssignment.teacher_id == teacher.id)
        .all()
    )
    class_ids = sorted({a.class_id for a in assignments})
    subject_ids = sorted({a.subject_id for a in assignments})

    total_students = 0
    if class_ids:
        total_students = (
            db.query(func.count(func.distinct(StudentEnrollment.student_id)))
            .filter(StudentEnrollment.class_id.in_(class_ids))
            .scalar()
            or 0
        )

    pairs = [(a.class_id, a.subject_id) for a in assignments]
    today_present = 0
    today_absent = 0
    if pairs:
        pair_filter = or_(
            *[and_(Attendance.class_id == cid, Attendance.subject_id == sid) for cid, sid in pairs]
        )
        today_present = (
            db.query(func.count(Attendance.id))
            .filter(pair_filter, Attendance.date == today, Attendance.status == "present")
            .scalar()
            or 0
        )
        today_absent = (
            db.query(func.count(Attendance.id))
            .filter(pair_filter, Attendance.date == today, Attendance.status == "absent")
            .scalar()
            or 0
        )

    assignment_summaries = []
    for a in assignments:
        tot = (
            db.query(func.count(Attendance.id))
            .filter(Attendance.class_id == a.class_id, Attendance.subject_id == a.subject_id)
            .scalar()
            or 0
        )
        pres = (
            db.query(func.count(Attendance.id))
            .filter(
                Attendance.class_id == a.class_id,
                Attendance.subject_id == a.subject_id,
                Attendance.status == "present",
            )
            .scalar()
            or 0
        )
        m = compute_attendance_metrics(pres, tot, threshold, near_margin)
        assignment_summaries.append(
            {
                "assignment_id": a.id,
                "class_id": a.class_id,
                "class_name": a.classroom.name if a.classroom else "",
                "subject_id": a.subject_id,
                "subject_code": a.subject.code if a.subject else "",
                "subject_name": a.subject.name if a.subject else "",
                **m,
            }
        )

    recent_sessions = []
    if pairs:
        pair_filter = or_(
            *[and_(Attendance.class_id == cid, Attendance.subject_id == sid) for cid, sid in pairs]
        )
        sess_rows = (
            db.query(
                Attendance.date,
                ClassRoom.id,
                ClassRoom.name,
                Subject.id,
                Subject.code,
                Subject.name,
                func.count(Attendance.id),
            )
            .join(ClassRoom, Attendance.class_id == ClassRoom.id)
            .join(Subject, Attendance.subject_id == Subject.id)
            .filter(pair_filter)
            .group_by(Attendance.date, ClassRoom.id, ClassRoom.name, Subject.id, Subject.code, Subject.name)
            .order_by(Attendance.date.desc())
            .limit(8)
            .all()
        )
        for d_val, cid, cname, sid, scode, sname, cnt in sess_rows:
            pres_cnt = (
                db.query(func.count(Attendance.id))
                .filter(
                    Attendance.date == d_val,
                    Attendance.class_id == cid,
                    Attendance.subject_id == sid,
                    Attendance.status == "present",
                )
                .scalar()
                or 0
            )
            recent_sessions.append(
                {
                    "date": d_val.isoformat(),
                    "class_id": cid,
                    "class_name": cname,
                    "subject_id": sid,
                    "subject_name": f"{scode} - {sname}",
                    "present": pres_cnt,
                    "total": cnt,
                    "percentage": round((pres_cnt / cnt) * 100, 1) if cnt else 0.0,
                }
            )

    return {
        "teacher": {
            "id": teacher.id,
            "full_name": teacher.user.full_name,
            "employee_id": teacher.employee_id,
            "department": teacher.department,
            "designation": teacher.designation,
        },
        "kpis": {
            "assigned_classes": len(class_ids),
            "assigned_subjects": len(subject_ids),
            "total_students": total_students,
            "present_today": today_present,
            "absent_today": today_absent,
        },
        "assignment_summaries": assignment_summaries,
        "recent_sessions": recent_sessions,
    }


@router.get("/assignments")
def get_my_assignments(
    teacher: Teacher = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    assignments = (
        db.query(TeacherAssignment)
        .filter(TeacherAssignment.teacher_id == teacher.id)
        .all()
    )
    classes_map = {}
    subjects_map = {}
    items = []
    for a in assignments:
        if a.classroom:
            classes_map[a.class_id] = {
                "id": a.classroom.id,
                "name": a.classroom.name,
                "academic_year": a.classroom.academic_year,
                "student_count": len(a.classroom.student_enrollments),
            }
        if a.subject:
            subjects_map[a.subject_id] = {
                "id": a.subject.id,
                "code": a.subject.code,
                "name": a.subject.name,
                "credits": a.subject.credits,
            }
        items.append(
            {
                "id": a.id,
                "class_id": a.class_id,
                "class_name": a.classroom.name if a.classroom else "",
                "subject_id": a.subject_id,
                "subject_code": a.subject.code if a.subject else "",
                "subject_name": a.subject.name if a.subject else "",
            }
        )
    return {
        "assignments": items,
        "classes": list(classes_map.values()),
        "subjects": list(subjects_map.values()),
    }


@router.get("/students")
def get_assigned_students(
    class_id: Optional[int] = None,
    search: Optional[str] = None,
    teacher: Teacher = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    assigned_class_ids = [
        a.class_id
        for a in db.query(TeacherAssignment)
        .filter(TeacherAssignment.teacher_id == teacher.id)
        .all()
    ]
    if class_id is not None:
        _verify_class_access(db, teacher.id, class_id)
        target_class_ids = [class_id]
    else:
        target_class_ids = list(set(assigned_class_ids))

    if not target_class_ids:
        return []

    q = (
        db.query(Student, ClassRoom)
        .join(StudentEnrollment, Student.id == StudentEnrollment.student_id)
        .join(ClassRoom, StudentEnrollment.class_id == ClassRoom.id)
        .filter(StudentEnrollment.class_id.in_(target_class_ids))
    )
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Student.full_name.ilike(term),
                Student.enrollment_number.ilike(term),
                Student.roll_number.ilike(term),
            )
        )

    rows = q.order_by(ClassRoom.name.asc(), Student.roll_number.asc()).all()
    return [
        {
            "id": stu.id,
            "full_name": stu.full_name,
            "enrollment_number": stu.enrollment_number,
            "roll_number": stu.roll_number,
            "email": stu.email,
            "phone": stu.phone,
            "class_id": cls.id,
            "class_name": cls.name,
        }
        for stu, cls in rows
    ]


@router.get("/attendance/sheet")
def get_attendance_sheet(
    class_id: int = Query(..., gt=0),
    subject_id: int = Query(..., gt=0),
    attendance_date: date = Query(..., alias="date"),
    teacher: Teacher = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    _verify_assignment(db, teacher.id, class_id, subject_id)

    holiday = db.query(Holiday).filter(Holiday.date == attendance_date).first()
    students = (
        db.query(Student)
        .join(StudentEnrollment, Student.id == StudentEnrollment.student_id)
        .filter(StudentEnrollment.class_id == class_id)
        .order_by(Student.roll_number.asc())
        .all()
    )

    existing_records = (
        db.query(Attendance)
        .filter(
            Attendance.class_id == class_id,
            Attendance.subject_id == subject_id,
            Attendance.date == attendance_date,
        )
        .all()
    )
    existing_map = {r.student_id: r for r in existing_records}
    already_marked = len(existing_records) > 0

    return {
        "class_id": class_id,
        "subject_id": subject_id,
        "date": attendance_date.isoformat(),
        "already_marked": already_marked,
        "holiday": {"title": holiday.title, "description": holiday.description} if holiday else None,
        "students": [
            {
                "student_id": s.id,
                "full_name": s.full_name,
                "enrollment_number": s.enrollment_number,
                "roll_number": s.roll_number,
                "status": existing_map[s.id].status if s.id in existing_map else "present",
                "remarks": existing_map[s.id].remarks if s.id in existing_map else "",
            }
            for s in students
        ],
    }


@router.post("/attendance", status_code=status.HTTP_201_CREATED)
def mark_attendance(
    payload: AttendanceBulkSubmit,
    teacher: Teacher = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    _verify_assignment(db, teacher.id, payload.class_id, payload.subject_id)

    # Duplicate check for class + subject + date
    existing_session = (
        db.query(Attendance)
        .filter(
            Attendance.class_id == payload.class_id,
            Attendance.subject_id == payload.subject_id,
            Attendance.date == payload.date,
        )
        .first()
    )
    if existing_session:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Attendance has already been marked for this class, subject, and date. Use Edit Attendance to update.",
        )

    enrolled_ids = {
        e.student_id
        for e in db.query(StudentEnrollment)
        .filter(StudentEnrollment.class_id == payload.class_id)
        .all()
    }

    seen_students = set()
    present_cnt = 0
    absent_cnt = 0

    for item in payload.records:
        if item.student_id not in enrolled_ids:
            raise HTTPException(
                status_code=400,
                detail=f"Student ID {item.student_id} is not enrolled in this class.",
            )
        if item.student_id in seen_students:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate student ID {item.student_id} in attendance submission.",
            )
        seen_students.add(item.student_id)

        # Also protect against same student+subject+date across classes
        dup_student = (
            db.query(Attendance)
            .filter(
                Attendance.student_id == item.student_id,
                Attendance.subject_id == payload.subject_id,
                Attendance.date == payload.date,
            )
            .first()
        )
        if dup_student:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate attendance record detected for one or more students on this date and subject.",
            )

        db.add(
            Attendance(
                student_id=item.student_id,
                class_id=payload.class_id,
                subject_id=payload.subject_id,
                teacher_id=teacher.id,
                date=payload.date,
                status=item.status,
                remarks=item.remarks,
                updated_by_user_id=teacher.user_id,
            )
        )
        if item.status == "present":
            present_cnt += 1
        else:
            absent_cnt += 1

    db.flush()
    for sid in seen_students:
        check_and_notify_low_attendance(db, sid, payload.subject_id)

    log_activity(
        db=db,
        user=teacher.user,
        action="ATTENDANCE_MARKED",
        entity_type="attendance",
        entity_id=f"{payload.class_id}:{payload.subject_id}:{payload.date.isoformat()}",
        details=f"Marked attendance ({present_cnt} present, {absent_cnt} absent)",
    )
    db.commit()

    return {
        "message": "Attendance saved successfully.",
        "date": payload.date.isoformat(),
        "present": present_cnt,
        "absent": absent_cnt,
        "total": len(seen_students),
    }


@router.put("/attendance")
def update_attendance(
    payload: AttendanceBulkSubmit,
    teacher: Teacher = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    _verify_assignment(db, teacher.id, payload.class_id, payload.subject_id)

    enrolled_ids = {
        e.student_id
        for e in db.query(StudentEnrollment)
        .filter(StudentEnrollment.class_id == payload.class_id)
        .all()
    }

    existing_map = {
        r.student_id: r
        for r in db.query(Attendance)
        .filter(
            Attendance.class_id == payload.class_id,
            Attendance.subject_id == payload.subject_id,
            Attendance.date == payload.date,
        )
        .all()
    }
    if not existing_map:
        raise HTTPException(
            status_code=404,
            detail="No existing attendance session found for this date. Mark attendance first.",
        )

    subj = db.query(Subject).filter(Subject.id == payload.subject_id).first()
    updated_count = 0

    for item in payload.records:
        if item.student_id not in enrolled_ids:
            raise HTTPException(
                status_code=400,
                detail=f"Student ID {item.student_id} is not enrolled in this class.",
            )
        rec = existing_map.get(item.student_id)
        if rec:
            changed = rec.status != item.status
            rec.status = item.status
            rec.remarks = item.remarks
            rec.updated_by_user_id = teacher.user_id
            if changed:
                updated_count += 1
                stu = db.query(Student).filter(Student.id == item.student_id).first()
                if stu and stu.user_id:
                    create_notification(
                        db=db,
                        user_id=stu.user_id,
                        title="Attendance Updated",
                        message=(
                            f"Your attendance for {subj.name if subj else 'Subject'} on "
                            f"{payload.date.isoformat()} was updated to '{item.status.title()}'."
                        ),
                        category="attendance_update",
                    )
        else:
            db.add(
                Attendance(
                    student_id=item.student_id,
                    class_id=payload.class_id,
                    subject_id=payload.subject_id,
                    teacher_id=teacher.id,
                    date=payload.date,
                    status=item.status,
                    remarks=item.remarks,
                    updated_by_user_id=teacher.user_id,
                )
            )
            updated_count += 1

    db.flush()
    for item in payload.records:
        check_and_notify_low_attendance(db, item.student_id, payload.subject_id)

    log_activity(
        db=db,
        user=teacher.user,
        action="ATTENDANCE_UPDATED",
        entity_type="attendance",
        entity_id=f"{payload.class_id}:{payload.subject_id}:{payload.date.isoformat()}",
        details=f"Updated attendance ({updated_count} changes)",
    )
    db.commit()

    return {
        "message": "Attendance updated successfully.",
        "updated_changes": updated_count,
    }


@router.get("/attendance/history")
def attendance_history(
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    teacher: Teacher = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    assignments = (
        db.query(TeacherAssignment)
        .filter(TeacherAssignment.teacher_id == teacher.id)
        .all()
    )
    pairs = {(a.class_id, a.subject_id) for a in assignments}
    if not pairs:
        return {"total": 0, "page": page, "page_size": page_size, "items": []}

    if class_id and subject_id:
        _verify_assignment(db, teacher.id, class_id, subject_id)
    elif class_id:
        _verify_class_access(db, teacher.id, class_id)

    pair_filter = or_(
        *[and_(Attendance.class_id == cid, Attendance.subject_id == sid) for cid, sid in pairs]
    )

    q = (
        db.query(Attendance, Student, ClassRoom, Subject)
        .join(Student, Attendance.student_id == Student.id)
        .join(ClassRoom, Attendance.class_id == ClassRoom.id)
        .join(Subject, Attendance.subject_id == Subject.id)
        .filter(pair_filter)
    )
    if class_id:
        q = q.filter(Attendance.class_id == class_id)
    if subject_id:
        q = q.filter(Attendance.subject_id == subject_id)
    if start_date:
        q = q.filter(Attendance.date >= start_date)
    if end_date:
        q = q.filter(Attendance.date <= end_date)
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
        q.order_by(Attendance.date.desc(), Student.roll_number.asc())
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
                "class_id": cls.id,
                "class_name": cls.name,
                "subject_id": subj.id,
                "subject_name": f"{subj.code} - {subj.name}",
                "student_id": stu.id,
                "student_name": stu.full_name,
                "enrollment_number": stu.enrollment_number,
                "roll_number": stu.roll_number,
                "status": att.status,
                "remarks": att.remarks,
            }
            for att, stu, cls, subj in rows
        ],
    }


@router.get("/calendar")
def teacher_calendar(
    month: Optional[str] = Query(default=None, pattern="^\\d{4}-\\d{2}$"),
    class_id: Optional[int] = None,
    teacher: Teacher = Depends(require_teacher),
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

    assignments = (
        db.query(TeacherAssignment)
        .filter(TeacherAssignment.teacher_id == teacher.id)
        .all()
    )
    pairs = {(a.class_id, a.subject_id) for a in assignments}
    if class_id is not None:
        _verify_class_access(db, teacher.id, class_id)
        pairs = {(cid, sid) for cid, sid in pairs if cid == class_id}

    holidays = (
        db.query(Holiday)
        .filter(Holiday.date >= start_d, Holiday.date < end_d)
        .all()
    )

    days: dict[str, dict] = {}
    if pairs:
        pair_filter = or_(
            *[and_(Attendance.class_id == cid, Attendance.subject_id == sid) for cid, sid in pairs]
        )
        rows = (
            db.query(Attendance.date, Attendance.status, func.count(Attendance.id))
            .filter(pair_filter, Attendance.date >= start_d, Attendance.date < end_d)
            .group_by(Attendance.date, Attendance.status)
            .all()
        )
        for d_val, st_val, cnt in rows:
            k = d_val.isoformat()
            if k not in days:
                days[k] = {"present": 0, "absent": 0}
            days[k][st_val] = cnt

    return {
        "month": f"{year_i:04d}-{month_i:02d}",
        "days": days,
        "holidays": [
            {"date": h.date.isoformat(), "title": h.title, "description": h.description}
            for h in holidays
        ],
    }
