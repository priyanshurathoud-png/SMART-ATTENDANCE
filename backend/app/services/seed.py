from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.config import get_settings
from app.models import SystemSetting, User
from app.services.otp import normalize_phone


DEFAULT_SETTINGS = {
    "attendance_threshold": ("75", "Minimum required attendance percentage"),
    "near_threshold_margin": ("5", "Margin above threshold considered near threshold (yellow)"),
    "institution_name": ("Smart Institute of Technology", "Institution display name for reports"),
    "academic_year": ("2026-27", "Default active academic year"),
}


def ensure_initial_admin_and_settings(db: Session) -> None:
    settings = get_settings()

    for key, (val, desc) in DEFAULT_SETTINGS.items():
        existing = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if not existing:
            db.add(SystemSetting(key=key, value=val, description=desc))

    admin_phone = normalize_phone(settings.ADMIN_PHONE) or settings.ADMIN_PHONE
    admin_recovery = (settings.ADMIN_RECOVERY_EMAIL or "").strip().lower() or None
    admin_user = db.query(User).filter(User.role == "admin").first()
    if not admin_user:
        admin_user = User(
            full_name=settings.ADMIN_FULL_NAME,
            email=settings.ADMIN_EMAIL.lower(),
            phone=admin_phone,
            recovery_email=admin_recovery,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            role="admin",
            approval_status="approved",
            is_active=True,
        )
        db.add(admin_user)
    else:
        if admin_phone and (not admin_user.phone or admin_user.phone == "9000000000"):
            admin_user.phone = admin_phone
        if admin_recovery and not admin_user.recovery_email:
            admin_user.recovery_email = admin_recovery

    db.commit()
