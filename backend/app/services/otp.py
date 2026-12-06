import re
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Optional

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.auth.security import hash_password, verify_password
from app.config import get_settings
from app.models import OtpCode, User


def normalize_phone(phone: Optional[str]) -> str:
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def mask_phone(phone: str) -> str:
    norm = normalize_phone(phone)
    if len(norm) <= 4:
        return "****"
    return ("*" * (len(norm) - 4)) + norm[-4:]


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        return f"{local[:1]}***@{domain}"
    return f"{local[:2]}***{local[-1]}@{domain}"


def _send_email_otp(to_email: str, code: str) -> dict:
    settings = get_settings()
    if settings.SMTP_USER and settings.SMTP_APP_PASSWORD:
        msg = EmailMessage()
        msg["Subject"] = "SMART ATTENDANCE — Admin Recovery OTP"
        msg["From"] = settings.SMTP_USER
        msg["To"] = to_email
        msg.set_content(
            f"Your SMART ATTENDANCE Admin account recovery OTP is: {code}\n"
            f"Valid for {settings.OTP_EXPIRE_MINUTES} minutes. Do not share this code."
        )
        try:
            with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                server.login(settings.SMTP_USER, settings.SMTP_APP_PASSWORD)
                server.send_message(msg)
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to send recovery email via SMTP: {exc}",
            )
        return {"delivery": "email", "provider": "smtp"}

    print(f"\n[SMART ATTENDANCE RECOVERY EMAIL OTP] To: {to_email} | OTP: {code}\n", flush=True)
    result = {"delivery": "console", "provider": "console"}
    if settings.APP_ENV.lower() == "development":
        result["dev_otp"] = code
    return result


def generate_and_send_email_otp(db: Session, user: User, target_email: str, purpose: str) -> dict:
    settings = get_settings()
    db.query(OtpCode).filter(
        OtpCode.user_id == user.id,
        OtpCode.purpose == purpose,
        OtpCode.is_used.is_(False),
    ).update({"is_used": True})

    code = f"{secrets.randbelow(900000) + 100000}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)

    db.add(
        OtpCode(
            user_id=user.id,
            phone=target_email.lower(),
            purpose=purpose,
            code_hash=hash_password(code),
            attempts=0,
            is_used=False,
            expires_at=expires_at,
        )
    )
    db.flush()

    delivery_info = _send_email_otp(target_email, code)
    return {
        "email_masked": mask_email(target_email),
        "expires_in_seconds": settings.OTP_EXPIRE_MINUTES * 60,
        **delivery_info,
    }


def _send_sms(phone: str, code: str, purpose: str) -> dict:
    settings = get_settings()
    provider = (settings.SMS_PROVIDER or "console").strip().lower()
    norm = normalize_phone(phone)
    purpose_text = "Admin Sign In" if purpose == "admin_login" else "Admin Password Setup/Reset"
    sms_body = (
        f"Your SMART ATTENDANCE OTP for {purpose_text} is {code}. "
        f"Valid for {settings.OTP_EXPIRE_MINUTES} minutes. Do not share."
    )

    if provider == "fast2sms":
        if not settings.FAST2SMS_API_KEY:
            raise HTTPException(
                status_code=500,
                detail="FAST2SMS_API_KEY is missing in .env configuration.",
            )
        resp = httpx.post(
            "https://www.fast2sms.com/dev/bulkV2",
            headers={"authorization": settings.FAST2SMS_API_KEY},
            json={
                "route": "q",
                "message": sms_body,
                "language": "english",
                "flash": 0,
                "numbers": norm,
            },
            timeout=10.0,
        )
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"SMS delivery failed via Fast2SMS: {resp.text}",
            )
        return {"delivery": "sms", "provider": "fast2sms"}

    if provider == "twilio":
        if not (settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_FROM_NUMBER):
            raise HTTPException(
                status_code=500,
                detail="Twilio credentials are missing in .env configuration.",
            )
        to_number = f"+91{norm}" if len(norm) == 10 else f"+{norm}"
        resp = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json",
            auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
            data={
                "From": settings.TWILIO_FROM_NUMBER,
                "To": to_number,
                "Body": sms_body,
            },
            timeout=10.0,
        )
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"SMS delivery failed via Twilio: {resp.text}",
            )
        return {"delivery": "sms", "provider": "twilio"}

    # Console / local development mode
    print(f"\n[SMART ATTENDANCE OTP] To: {norm} | Purpose: {purpose} | OTP: {code}\n", flush=True)
    result = {"delivery": "console", "provider": "console"}
    if settings.APP_ENV.lower() == "development":
        result["dev_otp"] = code
    return result


def generate_and_send_otp(db: Session, user: User, purpose: str) -> dict:
    settings = get_settings()
    norm = normalize_phone(user.phone)
    if not norm:
        raise HTTPException(
            status_code=400,
            detail="No mobile number is configured on this Admin account.",
        )

    # Invalidate previous unused OTPs for this user + purpose
    db.query(OtpCode).filter(
        OtpCode.user_id == user.id,
        OtpCode.purpose == purpose,
        OtpCode.is_used.is_(False),
    ).update({"is_used": True})

    code = f"{secrets.randbelow(900000) + 100000}"
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)

    otp_row = OtpCode(
        user_id=user.id,
        phone=norm,
        purpose=purpose,
        code_hash=hash_password(code),
        attempts=0,
        is_used=False,
        expires_at=expires_at,
    )
    db.add(otp_row)
    db.flush()

    delivery_info = _send_sms(norm, code, purpose)
    return {
        "phone_masked": mask_phone(norm),
        "expires_in_seconds": settings.OTP_EXPIRE_MINUTES * 60,
        **delivery_info,
    }


def verify_otp_code(db: Session, user: User, purpose: str, code: str) -> None:
    settings = get_settings()
    otp_row = (
        db.query(OtpCode)
        .filter(
            OtpCode.user_id == user.id,
            OtpCode.purpose == purpose,
            OtpCode.is_used.is_(False),
        )
        .order_by(OtpCode.created_at.desc(), OtpCode.id.desc())
        .first()
    )
    if not otp_row:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active OTP found. Please request a new OTP.",
        )

    expires_at = otp_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) > expires_at:
        otp_row.is_used = True
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP has expired. Please request a new OTP.",
        )

    if otp_row.attempts >= settings.OTP_MAX_ATTEMPTS:
        otp_row.is_used = True
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum OTP attempts exceeded. Please request a new OTP.",
        )

    if not verify_password(code.strip(), otp_row.code_hash):
        otp_row.attempts += 1
        db.commit()
        remaining = max(0, settings.OTP_MAX_ATTEMPTS - otp_row.attempts)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid OTP. {remaining} attempt(s) remaining.",
        )

    otp_row.is_used = True
