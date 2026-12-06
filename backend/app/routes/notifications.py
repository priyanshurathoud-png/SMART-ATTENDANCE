from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, require_admin
from app.database.session import get_db
from app.models import Notification, User
from app.schemas.common import AnnouncementCreate
from app.services.audit import create_notification, log_activity

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


@router.get("")
def list_notifications(
    unread_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Notification).filter(
        or_(Notification.user_id == current_user.id, Notification.user_id.is_(None))
    )
    if unread_only:
        q = q.filter(Notification.is_read.is_(False))
    items = q.order_by(Notification.created_at.desc()).limit(40).all()
    unread_count = (
        db.query(Notification)
        .filter(
            or_(Notification.user_id == current_user.id, Notification.user_id.is_(None)),
            Notification.is_read.is_(False),
        )
        .count()
    )
    return {
        "unread_count": unread_count,
        "items": [
            {
                "id": n.id,
                "title": n.title,
                "message": n.message,
                "category": n.category,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in items
        ],
    }


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    n = (
        db.query(Notification)
        .filter(
            Notification.id == notification_id,
            or_(Notification.user_id == current_user.id, Notification.user_id.is_(None)),
        )
        .first()
    )
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"message": "Notification marked as read."}


@router.post("/read-all")
def mark_all_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(Notification).filter(
        Notification.user_id == current_user.id, Notification.is_read.is_(False)
    ).update({"is_read": True})
    db.commit()
    return {"message": "All notifications marked as read."}


@router.post("/announcements", status_code=status.HTTP_201_CREATED)
def broadcast_announcement(
    payload: AnnouncementCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = db.query(User).filter(User.is_active.is_(True), User.approval_status == "approved")
    if payload.target_role in ("teacher", "student"):
        q = q.filter(User.role == payload.target_role)
    else:
        q = q.filter(User.role.in_(["teacher", "student"]))

    recipients = q.all()
    for user in recipients:
        create_notification(
            db=db,
            user_id=user.id,
            title=payload.title.strip(),
            message=payload.message.strip(),
            category="announcement",
        )

    log_activity(
        db=db,
        user=admin,
        action="ANNOUNCEMENT_SENT",
        entity_type="notification",
        details=f"Sent announcement '{payload.title}' to {len(recipients)} user(s) ({payload.target_role})",
    )
    db.commit()
    return {"sent_to": len(recipients), "message": f"Announcement sent to {len(recipients)} user(s)."}
