from typing import Optional
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ActivityLog, Notification, SystemSetting, User


def log_activity(
    db: Session,
    user: Optional[User],
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    details: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> ActivityLog:
    entry = ActivityLog(
        user_id=user.id if user else None,
        actor_name=user.full_name if user else "System",
        actor_role=user.role if user else "system",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details,
        ip_address=ip_address,
    )
    db.add(entry)
    return entry


def create_notification(
    db: Session,
    user_id: Optional[int],
    title: str,
    message: str,
    category: str = "announcement",
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        category=category,
        is_read=False,
    )
    db.add(notif)
    return notif


def get_threshold_settings(db: Session) -> tuple[int, int]:
    app_settings = get_settings()
    threshold_row = (
        db.query(SystemSetting)
        .filter(SystemSetting.key == "attendance_threshold")
        .first()
    )
    margin_row = (
        db.query(SystemSetting)
        .filter(SystemSetting.key == "near_threshold_margin")
        .first()
    )
    try:
        threshold = int(threshold_row.value) if threshold_row else app_settings.DEFAULT_ATTENDANCE_THRESHOLD
    except ValueError:
        threshold = app_settings.DEFAULT_ATTENDANCE_THRESHOLD
    try:
        margin = int(margin_row.value) if margin_row else app_settings.NEAR_THRESHOLD_MARGIN
    except ValueError:
        margin = app_settings.NEAR_THRESHOLD_MARGIN
    return threshold, margin
