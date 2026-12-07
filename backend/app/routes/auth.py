import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.security import create_access_token, hash_password, verify_password
from app.database.session import get_db
from app.models import (
    Branch,
    Notification,
    Section,
    Semester,
    Student,
    SystemSetting,
    Teacher,
    User,
)
from app.schemas.auth import (
    AdminResetPasswordOtpRequest,
    AdminResetViaRecoveryEmailRequest,
    AdminSendLoginOtpRequest,
    AdminSendRecoveryEmailOtpRequest,
    AdminSendResetOtpRequest,
    AdminVerifyLoginOtpRequest,
    LoginRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    StudentRegisterRequest,
    TeacherRegisterRequest,
)
from app.services.audit import create_notification, log_activity
from app.services.otp import (
    generate_and_send_email_otp,
    generate_and_send_otp,
    normalize_phone,
    verify_otp_code,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _find_admin_by_phone(db: Session, phone: str) -> User:
    norm = normalize_phone(phone)
    admins = db.query(User).filter(User.role == "admin").all()
    for adm in admins:
        if normalize_phone(adm.phone) == norm:
            return adm
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No Admin account is registered with this mobile number.",
    )


def _serialize_user_bundle(db: Session, user: User) -> dict:
    data = {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "recovery_email": user.recovery_email,
        "role": user.role,
        "approval_status": user.approval_status,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
    if user.role == "teacher" and user.teacher_profile:
        t = user.teacher_profile
        data["teacher"] = {
            "id": t.id,
            "employee_id": t.employee_id,
            "department": t.department,
            "designation": t.designation,
        }
    elif user.role == "student" and user.student_profile:
        s = user.student_profile
        data["student"] = {
            "id": s.id,
            "enrollment_number": s.enrollment_number,
            "roll_number": s.roll_number,
            "branch_id": s.branch_id,
            "branch_name": s.branch.name if s.branch else None,
            "branch_code": s.branch.code if s.branch else None,
            "semester_id": s.semester_id,
            "semester_name": s.semester.name if s.semester else None,
            "section_id": s.section_id,
            "section_name": s.section.name if s.section else None,
            "is_verified": s.is_verified,
        }
    unread_count = (
        db.query(Notification)
        .filter(Notification.user_id == user.id, Notification.is_read.is_(False))
        .count()
    )
    data["unread_notifications"] = unread_count
    return data


@router.get("/metadata")
def get_registration_metadata(db: Session = Depends(get_db)):
    branches = db.query(Branch).order_by(Branch.name.asc()).all()
    semesters = db.query(Semester).order_by(Semester.number.asc()).all()
    sections = db.query(Section).order_by(Section.name.asc()).all()
    inst_row = (
        db.query(SystemSetting)
        .filter(SystemSetting.key == "institution_name")
        .first()
    )
    return {
        "institution_name": inst_row.value if inst_row else "Smart Institute of Technology",
        "branches": [{"id": b.id, "name": b.name, "code": b.code} for b in branches],
        "semesters": [{"id": s.id, "name": s.name, "number": s.number} for s in semesters],
        "sections": [{"id": sec.id, "name": sec.name} for sec in sections],
    }


def _resolve_cohort_ids(
    db: Session,
    branch_id: int | None,
    semester_id: int | None,
    section_id: int | None,
    branch_text: str | None,
    semester_text: str | None,
    section_text: str | None,
) -> tuple[int, int, int]:
    b_id = branch_id
    if not b_id and branch_text:
        bt = branch_text.strip()
        b = (
            db.query(Branch)
            .filter(or_(func.lower(Branch.code) == bt.lower(), func.lower(Branch.name) == bt.lower()))
            .first()
        )
        if not b:
            raise HTTPException(status_code=400, detail=f"Branch '{bt}' not found in Admin records.")
        b_id = b.id

    s_id = semester_id
    if not s_id and semester_text:
        st = semester_text.strip()
        digits = re.search(r"\d+", st)
        sem = None
        if digits:
            sem = db.query(Semester).filter(Semester.number == int(digits.group(0))).first()
        if not sem:
            sem = db.query(Semester).filter(func.lower(Semester.name) == st.lower()).first()
        if not sem:
            raise HTTPException(status_code=400, detail=f"Semester '{st}' not found in Admin records.")
        s_id = sem.id

    sec_id = section_id
    if not sec_id and section_text:
        sect = section_text.strip()
        sec = db.query(Section).filter(func.lower(Section.name) == sect.lower()).first()
        if not sec:
            raise HTTPException(status_code=400, detail=f"Section '{sect}' not found in Admin records.")
        sec_id = sec.id

    if not (b_id and s_id and sec_id):
        raise HTTPException(status_code=400, detail="Branch, Semester, and Section are required.")
    return b_id, s_id, sec_id


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = None
    id_label = "Account"
    if payload.phone:
        norm = normalize_phone(payload.phone)
        id_label = f"Mobile Number '{payload.phone.strip()}'"
        q = db.query(User)
        if payload.expected_role:
            q = q.filter(User.role == payload.expected_role)
        for candidate in q.all():
            if normalize_phone(candidate.phone) == norm:
                user = candidate
                break
    elif payload.employee_id:
        emp = payload.employee_id.strip().lower()
        id_label = f"Employee ID '{payload.employee_id.strip()}'"
        teacher = (
            db.query(Teacher)
            .filter(func.lower(Teacher.employee_id) == emp)
            .first()
        )
        user = teacher.user if teacher else None
    elif payload.enrollment_number:
        enr = payload.enrollment_number.strip().lower()
        id_label = f"Enrollment Number '{payload.enrollment_number.strip()}'"
        student = (
            db.query(Student)
            .filter(func.lower(Student.enrollment_number) == enr)
            .first()
        )
        user = student.user if student else None
    elif payload.email:
        email = payload.email.strip().lower()
        id_label = f"Email '{email}'"
        user = db.query(User).filter(User.email == email).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"{id_label} not found. Please check your ID or register first.",
        )

    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Incorrect password for {id_label}. Admin can reset it from Edit profile.",
        )

    if payload.expected_role and user.role != payload.expected_role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This portal is for {payload.expected_role.title()} accounts only. Please use the {user.role.title()} login tab.",
        )

    if user.approval_status == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is pending Administrator approval.",
        )

    if user.approval_status == "rejected":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your registration was rejected by the Administrator.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is currently deactivated. Contact the Administrator.",
        )

    token = create_access_token(subject=str(user.id), role=user.role)
    ip = request.client.host if request.client else None
    log_activity(
        db=db,
        user=user,
        action="USER_LOGIN",
        entity_type="user",
        entity_id=str(user.id),
        details=f"{user.role.title()} logged in",
        ip_address=ip,
    )
    db.commit()

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _serialize_user_bundle(db, user),
    }


@router.post("/admin/send-login-otp")
def admin_send_login_otp(
    payload: AdminSendLoginOtpRequest, request: Request, db: Session = Depends(get_db)
):
    admin_user = _find_admin_by_phone(db, payload.phone)
    if not verify_password(payload.password, admin_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid mobile number or password.",
        )
    if not admin_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is deactivated.",
        )

    info = generate_and_send_otp(db, admin_user, purpose="admin_login")
    log_activity(
        db=db,
        user=admin_user,
        action="ADMIN_LOGIN_OTP_SENT",
        entity_type="user",
        entity_id=str(admin_user.id),
        details=f"Sent login OTP to {info['phone_masked']} via {info['provider']}",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    resp = {
        "message": f"6-digit OTP sent to {info['phone_masked']}.",
        "phone_masked": info["phone_masked"],
        "expires_in_seconds": info["expires_in_seconds"],
        "delivery": info["delivery"],
    }
    if "dev_otp" in info:
        resp["dev_otp"] = info["dev_otp"]
    return resp


@router.post("/admin/verify-login-otp")
def admin_verify_login_otp(
    payload: AdminVerifyLoginOtpRequest, request: Request, db: Session = Depends(get_db)
):
    admin_user = _find_admin_by_phone(db, payload.phone)
    if not admin_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is deactivated.",
        )

    verify_otp_code(db, admin_user, purpose="admin_login", code=payload.otp)
    token = create_access_token(subject=str(admin_user.id), role=admin_user.role)
    log_activity(
        db=db,
        user=admin_user,
        action="ADMIN_OTP_LOGIN",
        entity_type="user",
        entity_id=str(admin_user.id),
        details="Admin signed in using mobile number + password + OTP",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _serialize_user_bundle(db, admin_user),
    }


@router.post("/admin/send-reset-otp")
def admin_send_reset_otp(
    payload: AdminSendResetOtpRequest, request: Request, db: Session = Depends(get_db)
):
    admin_user = _find_admin_by_phone(db, payload.phone)
    info = generate_and_send_otp(db, admin_user, purpose="admin_reset_password")
    log_activity(
        db=db,
        user=admin_user,
        action="ADMIN_RESET_OTP_SENT",
        entity_type="user",
        entity_id=str(admin_user.id),
        details=f"Sent password setup/reset OTP to {info['phone_masked']}",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    resp = {
        "message": f"Password setup OTP sent to {info['phone_masked']}.",
        "phone_masked": info["phone_masked"],
        "expires_in_seconds": info["expires_in_seconds"],
        "delivery": info["delivery"],
    }
    if "dev_otp" in info:
        resp["dev_otp"] = info["dev_otp"]
    return resp


@router.post("/admin/reset-password-otp")
def admin_reset_password_otp(
    payload: AdminResetPasswordOtpRequest, request: Request, db: Session = Depends(get_db)
):
    admin_user = _find_admin_by_phone(db, payload.phone)
    verify_otp_code(db, admin_user, purpose="admin_reset_password", code=payload.otp)

    admin_user.password_hash = hash_password(payload.new_password)
    log_activity(
        db=db,
        user=admin_user,
        action="ADMIN_PASSWORD_SET_VIA_OTP",
        entity_type="user",
        entity_id=str(admin_user.id),
        details="Admin password set/reset via mobile OTP verification",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"message": "Admin password updated successfully. You can now sign in with your mobile number, new password, and OTP."}


@router.post("/admin/send-recovery-email-otp")
def admin_send_recovery_email_otp(
    payload: AdminSendRecoveryEmailOtpRequest, request: Request, db: Session = Depends(get_db)
):
    target = payload.recovery_email.strip().lower()
    admin_user = (
        db.query(User)
        .filter(User.role == "admin", User.recovery_email == target)
        .first()
    )
    if not admin_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This email is not configured as an Admin recovery email.",
        )

    info = generate_and_send_email_otp(
        db, admin_user, target_email=target, purpose="admin_recovery_email"
    )
    log_activity(
        db=db,
        user=admin_user,
        action="ADMIN_RECOVERY_EMAIL_OTP_SENT",
        entity_type="user",
        entity_id=str(admin_user.id),
        details=f"Sent recovery OTP to {info['email_masked']} via {info['provider']}",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    resp = {
        "message": f"Recovery OTP sent to {info['email_masked']}.",
        "email_masked": info["email_masked"],
        "expires_in_seconds": info["expires_in_seconds"],
        "delivery": info["delivery"],
    }
    if "dev_otp" in info:
        resp["dev_otp"] = info["dev_otp"]
    return resp


@router.post("/admin/reset-via-recovery-email")
def admin_reset_via_recovery_email(
    payload: AdminResetViaRecoveryEmailRequest, request: Request, db: Session = Depends(get_db)
):
    target = payload.recovery_email.strip().lower()
    admin_user = (
        db.query(User)
        .filter(User.role == "admin", User.recovery_email == target)
        .first()
    )
    if not admin_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This email is not configured as an Admin recovery email.",
        )

    verify_otp_code(db, admin_user, purpose="admin_recovery_email", code=payload.otp)
    admin_user.password_hash = hash_password(payload.new_password)
    if payload.new_phone:
        norm = normalize_phone(payload.new_phone)
        if len(norm) < 10:
            raise HTTPException(status_code=400, detail="Invalid mobile number.")
        admin_user.phone = norm

    log_activity(
        db=db,
        user=admin_user,
        action="ADMIN_RECOVERED_VIA_GMAIL",
        entity_type="user",
        entity_id=str(admin_user.id),
        details="Admin recovered/updated credentials via recovery Gmail OTP",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {
        "message": "Admin credentials updated via Recovery Gmail OTP. You can now sign in with your mobile number, new password, and OTP.",
        "phone": admin_user.phone,
    }


@router.post("/register/teacher", status_code=status.HTTP_201_CREATED)
def register_teacher(
    payload: TeacherRegisterRequest, request: Request, db: Session = Depends(get_db)
):
    emp_clean = payload.employee_id.strip()
    if (
        db.query(Teacher)
        .filter(func.lower(Teacher.employee_id) == emp_clean.lower())
        .first()
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This Employee ID is already registered.",
        )

    if payload.email:
        email = payload.email.strip().lower()
    else:
        slug = re.sub(r"[^a-z0-9._-]", "", emp_clean.lower()) or "teacher"
        email = f"{slug}@faculty.smartattendance.edu"

    if db.query(User).filter(User.email == email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email or Employee ID already exists.",
        )

    user = User(
        full_name=payload.full_name,
        email=email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role="teacher",
        approval_status="pending",
        is_active=True,
    )
    db.add(user)
    db.flush()

    teacher = Teacher(
        user_id=user.id,
        employee_id=emp_clean,
        department=payload.department,
        designation="Faculty",
    )
    db.add(teacher)

    admins = db.query(User).filter(User.role == "admin", User.is_active.is_(True)).all()
    for admin in admins:
        create_notification(
            db=db,
            user_id=admin.id,
            title="New Teacher Registration Pending",
            message=f"{user.full_name} ({teacher.employee_id}, {teacher.department}) requested teacher access.",
            category="teacher_approval",
        )

    log_activity(
        db=db,
        user=user,
        action="TEACHER_REGISTERED",
        entity_type="teacher",
        entity_id=str(teacher.employee_id),
        details="Teacher registration submitted for Admin approval",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    return {
        "message": "Teacher registration submitted successfully. Your account awaits Admin approval.",
        "approval_status": "pending",
    }


@router.post("/register/student", status_code=status.HTTP_201_CREATED)
def register_student(
    payload: StudentRegisterRequest, request: Request, db: Session = Depends(get_db)
):
    student_record = (
        db.query(Student)
        .filter(func.lower(Student.enrollment_number) == payload.enrollment_number.strip().lower())
        .first()
    )
    if not student_record:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enrollment number not found in Admin student records. Please contact the Administrator.",
        )

    if student_record.user_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A student account is already registered for this enrollment number.",
        )

    b_id, sem_id, sec_id = _resolve_cohort_ids(
        db,
        payload.branch_id,
        payload.semester_id,
        payload.section_id,
        payload.branch,
        payload.semester,
        payload.section,
    )

    if (
        student_record.roll_number.strip().lower() != payload.roll_number.strip().lower()
        or student_record.branch_id != b_id
        or student_record.semester_id != sem_id
        or student_record.section_id != sec_id
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Student details (Roll Number, Branch, Semester, or Section) do not match Admin records.",
        )

    email = (
        payload.email.strip().lower()
        if payload.email
        else (student_record.email or f"{student_record.enrollment_number.lower()}@student.smartattendance.edu")
    )

    if db.query(User).filter(User.email == email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        full_name=payload.full_name,
        email=email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role="student",
        approval_status="pending",
        is_active=True,
    )
    db.add(user)
    db.flush()

    student_record.user_id = user.id
    student_record.full_name = payload.full_name
    student_record.email = email
    student_record.phone = payload.phone
    student_record.is_verified = True

    admins = db.query(User).filter(User.role == "admin", User.is_active.is_(True)).all()
    for admin in admins:
        create_notification(
            db=db,
            user_id=admin.id,
            title="New Student Registration Pending",
            message=f"{user.full_name} ({student_record.enrollment_number}) verified against records and awaits approval.",
            category="student_approval",
        )

    log_activity(
        db=db,
        user=user,
        action="STUDENT_REGISTERED",
        entity_type="student",
        entity_id=str(student_record.enrollment_number),
        details="Student registration verified against Admin record and submitted for approval",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    return {
        "message": "Student record verified and registration submitted. Your account awaits Admin approval.",
        "approval_status": "pending",
    }


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _serialize_user_bundle(db, current_user)


@router.put("/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name:
        current_user.full_name = payload.full_name.strip()
    if payload.phone is not None:
        current_user.phone = payload.phone.strip()

    if current_user.role == "teacher" and current_user.teacher_profile:
        if payload.department:
            current_user.teacher_profile.department = payload.department.strip()
        if payload.designation:
            current_user.teacher_profile.designation = payload.designation.strip()
    elif current_user.role == "student" and current_user.student_profile:
        if payload.full_name:
            current_user.student_profile.full_name = payload.full_name.strip()
        if payload.phone is not None:
            current_user.student_profile.phone = payload.phone.strip()

    log_activity(
        db=db,
        user=current_user,
        action="PROFILE_UPDATED",
        entity_type="user",
        entity_id=str(current_user.id),
        details="User updated own profile",
    )
    db.commit()
    db.refresh(current_user)
    return _serialize_user_bundle(db, current_user)


@router.post("/change-password")
def change_password(
    payload: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    current_user.password_hash = hash_password(payload.new_password)
    log_activity(
        db=db,
        user=current_user,
        action="PASSWORD_CHANGED",
        entity_type="user",
        entity_id=str(current_user.id),
        details="Password changed successfully",
    )
    db.commit()
    return {"message": "Password updated successfully."}
