from datetime import date, datetime, timezone
from typing import Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Attendance, Notification, Student, Subject
from app.services.audit import create_notification, get_threshold_settings


def compute_attendance_metrics(
    present_count: int,
    total_count: int,
    threshold: int = 75,
    near_margin: int = 5,
) -> dict:
    absent_count = max(0, total_count - present_count)
    if total_count <= 0:
        return {
            "present": 0,
            "absent": 0,
            "total": 0,
            "percentage": 0.0,
            "indicator": "neutral",
            "status_label": "No Classes Yet",
            "threshold": threshold,
        }

    percentage = round((present_count / total_count) * 100.0, 2)
    if percentage < threshold:
        indicator = "red"
        status_label = "Below Threshold"
    elif percentage < (threshold + near_margin):
        indicator = "yellow"
        status_label = "Near Threshold"
    else:
        indicator = "green"
        status_label = "Above Threshold"

    return {
        "present": present_count,
        "absent": absent_count,
        "total": total_count,
        "percentage": percentage,
        "indicator": indicator,
        "status_label": status_label,
        "threshold": threshold,
    }


def get_student_overall_metrics(db: Session, student_id: int) -> dict:
    threshold, near_margin = get_threshold_settings(db)
    total_count = (
        db.query(func.count(Attendance.id))
        .filter(Attendance.student_id == student_id)
        .scalar()
        or 0
    )
    present_count = (
        db.query(func.count(Attendance.id))
        .filter(Attendance.student_id == student_id, Attendance.status == "present")
        .scalar()
        or 0
    )
    return compute_attendance_metrics(present_count, total_count, threshold, near_margin)


def check_and_notify_low_attendance(
    db: Session, student_id: int, subject_id: Optional[int] = None
) -> None:
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student or not student.user_id:
        return

    threshold, _ = get_threshold_settings(db)
    metrics = get_student_overall_metrics(db, student_id)
    if metrics["total"] > 0 and metrics["percentage"] < threshold:
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        existing_today = (
            db.query(Notification)
            .filter(
                Notification.user_id == student.user_id,
                Notification.category == "low_attendance",
                Notification.created_at >= today_start,
            )
            .first()
        )
        if not existing_today:
            subject_note = ""
            if subject_id:
                subj = db.query(Subject).filter(Subject.id == subject_id).first()
                if subj:
                    subject_note = f" (updated after {subj.name})"
            create_notification(
                db=db,
                user_id=student.user_id,
                title="Low Attendance Alert",
                message=(
                    f"Your overall attendance is {metrics['percentage']}% "
                    f"({metrics['present']}/{metrics['total']}), which is below the "
                    f"{threshold}% requirement{subject_note}."
                ),
                category="low_attendance",
            )
