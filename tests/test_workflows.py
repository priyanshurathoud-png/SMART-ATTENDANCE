from datetime import date
from io import BytesIO
from openpyxl import Workbook, load_workbook


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_01_to_15_full_attendance_workflows(client):
    # 1. Health & Frontend Index
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200

    # 1a. Admin Phone + OTP Password Setup/Reset & Phone + Password + OTP Login
    reset_otp_res = client.post("/api/auth/admin/send-reset-otp", json={"phone": "6268271961"})
    assert reset_otp_res.status_code == 200, reset_otp_res.text
    reset_otp = reset_otp_res.json()["dev_otp"]

    # Wrong OTP must fail
    bad_reset = client.post(
        "/api/auth/admin/reset-password-otp",
        json={
            "phone": "6268271961",
            "otp": "000000",
            "new_password": "NewAdmin@123",
            "confirm_password": "NewAdmin@123",
        },
    )
    assert bad_reset.status_code == 400

    ok_reset = client.post(
        "/api/auth/admin/reset-password-otp",
        json={
            "phone": "+91 6268271961",
            "otp": reset_otp,
            "new_password": "NewAdmin@123",
            "confirm_password": "NewAdmin@123",
        },
    )
    assert ok_reset.status_code == 200, ok_reset.text

    # 1b. Admin Recovery Gmail OTP (recovery-only email)
    rec_otp_res = client.post(
        "/api/auth/admin/send-recovery-email-otp",
        json={"recovery_email": "priyanshurathoud@gmail.com"},
    )
    assert rec_otp_res.status_code == 200, rec_otp_res.text
    rec_otp = rec_otp_res.json()["dev_otp"]
    rec_reset = client.post(
        "/api/auth/admin/reset-via-recovery-email",
        json={
            "recovery_email": "priyanshurathoud@gmail.com",
            "otp": rec_otp,
            "new_password": "RecoveredAdmin@123",
            "confirm_password": "RecoveredAdmin@123",
        },
    )
    assert rec_reset.status_code == 200, rec_reset.text

    # Direct Admin Login via Phone + Password (1-step simple login)
    direct_admin = client.post(
        "/api/auth/login",
        json={"phone": "6268271961", "password": "RecoveredAdmin@123", "expected_role": "admin"},
    )
    assert direct_admin.status_code == 200, direct_admin.text

    # Send Admin Login OTP using Phone + Recovered Password
    login_otp_res = client.post(
        "/api/auth/admin/send-login-otp",
        json={"phone": "6268271961", "password": "RecoveredAdmin@123"},
    )
    assert login_otp_res.status_code == 200, login_otp_res.text
    login_otp = login_otp_res.json()["dev_otp"]

    # Verify Login OTP
    res = client.post(
        "/api/auth/admin/verify-login-otp",
        json={"phone": "6268271961", "otp": login_otp},
    )
    assert res.status_code == 200, res.text
    admin_token = res.json()["access_token"]
    admin_hdr = _auth_header(admin_token)

    # Reusing the same OTP must fail
    reuse_res = client.post(
        "/api/auth/admin/verify-login-otp",
        json={"phone": "6268271961", "otp": login_otp},
    )
    assert reuse_res.status_code == 400

    # Admin sets up Academic Structure: Branch, Semester, Section, Class, Subject
    b_res = client.post("/api/admin/branches", json={"name": "Computer Science", "code": "CSE"}, headers=admin_hdr)
    assert b_res.status_code == 201
    branch_id = b_res.json()["id"]

    sem_res = client.post("/api/admin/semesters", json={"name": "Semester 5", "number": 5}, headers=admin_hdr)
    assert sem_res.status_code == 201
    sem_id = sem_res.json()["id"]

    sec_res = client.post("/api/admin/sections", json={"name": "A"}, headers=admin_hdr)
    assert sec_res.status_code == 201
    sec_id = sec_res.json()["id"]

    cls_res = client.post(
        "/api/admin/classes",
        json={"branch_id": branch_id, "semester_id": sem_id, "section_id": sec_id, "academic_year": "2026-27"},
        headers=admin_hdr,
    )
    assert cls_res.status_code == 201
    class_id = cls_res.json()["id"]

    # Second unassigned class for unauthorized access tests
    sec_b = client.post("/api/admin/sections", json={"name": "B"}, headers=admin_hdr).json()["id"]
    cls_b_id = client.post(
        "/api/admin/classes",
        json={"branch_id": branch_id, "semester_id": sem_id, "section_id": sec_b, "academic_year": "2026-27"},
        headers=admin_hdr,
    ).json()["id"]

    subj1_res = client.post(
        "/api/admin/subjects",
        json={"code": "CS501", "name": "Database Systems", "branch_id": branch_id, "semester_id": sem_id, "credits": 4},
        headers=admin_hdr,
    )
    assert subj1_res.status_code == 201
    subj1_id = subj1_res.json()["id"]

    subj2_id = client.post(
        "/api/admin/subjects",
        json={"code": "CS502", "name": "Operating Systems", "branch_id": branch_id, "semester_id": sem_id, "credits": 4},
        headers=admin_hdr,
    ).json()["id"]

    # 2. Teacher Registration (Employee ID based, no email required)
    t_reg = client.post(
        "/api/auth/register/teacher",
        json={
            "full_name": "Prof. Alan Turing",
            "phone": "9876543210",
            "employee_id": "EMP-101",
            "department": "Computer Science",
            "password": "Teacher@123",
            "confirm_password": "Teacher@123",
        },
    )
    assert t_reg.status_code == 201

    # Pending teacher cannot login before Admin approval
    t_login_pending = client.post(
        "/api/auth/login",
        json={"employee_id": "EMP-101", "password": "Teacher@123", "expected_role": "teacher"},
    )
    assert t_login_pending.status_code == 403

    # 3. Teacher Approval by Admin
    teachers = client.get("/api/admin/teachers?approval_status=pending", headers=admin_hdr).json()
    assert len(teachers) == 1
    teacher_id = teachers[0]["id"]
    assert client.post(f"/api/admin/teachers/{teacher_id}/approve", headers=admin_hdr).status_code == 200

    # Assign Class A + CS501 to Teacher (NOT Class B or CS502)
    assert (
        client.post(
            "/api/admin/assignments",
            json={"teacher_id": teacher_id, "class_id": class_id, "subject_id": subj1_id},
            headers=admin_hdr,
        ).status_code
        == 201
    )

    # 4. Teacher Login via Employee ID + Password (case-insensitive)
    t_login = client.post(
        "/api/auth/login",
        json={"employee_id": "emp-101", "password": "Teacher@123", "expected_role": "teacher"},
    )
    assert t_login.status_code == 200
    teacher_hdr = _auth_header(t_login.json()["access_token"])

    # Admin creates Student records first (required for student verification)
    s1_res = client.post(
        "/api/admin/students",
        json={
            "full_name": "Ada Lovelace",
            "enrollment_number": "ENR2026001",
            "roll_number": "CS01",
            "email": "ada@smartattendance.edu",
            "phone": "9998887771",
            "branch_id": branch_id,
            "semester_id": sem_id,
            "section_id": sec_id,
        },
        headers=admin_hdr,
    )
    assert s1_res.status_code == 201
    student1_id = s1_res.json()["id"]

    # Duplicate enrollment & conflicting roll number check
    dup_enr = client.post(
        "/api/admin/students",
        json={
            "full_name": "Other",
            "enrollment_number": "ENR2026001",
            "roll_number": "CS02",
            "email": "other@smartattendance.edu",
            "branch_id": branch_id,
            "semester_id": sem_id,
            "section_id": sec_id,
        },
        headers=admin_hdr,
    )
    assert dup_enr.status_code == 409

    dup_roll = client.post(
        "/api/admin/students",
        json={
            "full_name": "Other",
            "enrollment_number": "ENR2026002",
            "roll_number": "CS01",
            "email": "other@smartattendance.edu",
            "branch_id": branch_id,
            "semester_id": sem_id,
            "section_id": sec_id,
        },
        headers=admin_hdr,
    )
    assert dup_roll.status_code == 409

    # Add second student in Class A
    student2_id = client.post(
        "/api/admin/students",
        json={
            "full_name": "Grace Hopper",
            "enrollment_number": "ENR2026002",
            "roll_number": "CS02",
            "email": "grace@smartattendance.edu",
            "branch_id": branch_id,
            "semester_id": sem_id,
            "section_id": sec_id,
        },
        headers=admin_hdr,
    ).json()["id"]

    # 5 & 6. Student Registration & Verification against Admin record
    # Unregistered enrollment should fail verification
    bad_stu = client.post(
        "/api/auth/register/student",
        json={
            "full_name": "Fake Student",
            "enrollment_number": "UNKNOWN999",
            "roll_number": "99",
            "email": "fake@smartattendance.edu",
            "phone": "9000000001",
            "branch_id": branch_id,
            "semester_id": sem_id,
            "section_id": sec_id,
            "password": "Student@123",
            "confirm_password": "Student@123",
        },
    )
    assert bad_stu.status_code == 400

    # Valid registration matching Admin record via direct Branch/Sem/Section text
    s_reg = client.post(
        "/api/auth/register/student",
        json={
            "full_name": "Ada Lovelace",
            "enrollment_number": "ENR2026001",
            "roll_number": "CS01",
            "phone": "9998887771",
            "branch": "CSE",
            "semester": "5",
            "section": "A",
            "password": "Student@123",
            "confirm_password": "Student@123",
        },
    )
    assert s_reg.status_code == 201

    # Admin approves verified student registration
    assert client.post(f"/api/admin/students/{student1_id}/approve", headers=admin_hdr).status_code == 200

    # 7. Student Login via Enrollment Number + Password
    s_login = client.post(
        "/api/auth/login",
        json={"enrollment_number": "ENR2026001", "password": "Student@123", "expected_role": "student"},
    )
    assert s_login.status_code == 200
    student_hdr = _auth_header(s_login.json()["access_token"])

    # 8 & 9. Attendance Marking & Storage (across 4 dates for real calculation)
    dates = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    statuses_s1 = ["present", "present", "present", "absent"]  # 3/4 = 75.0% -> near threshold (yellow)
    statuses_s2 = ["present", "absent", "absent", "absent"]    # 1/4 = 25.0% -> below threshold (red)

    for d_str, st1, st2 in zip(dates, statuses_s1, statuses_s2):
        mark_res = client.post(
            "/api/teacher/attendance",
            json={
                "class_id": class_id,
                "subject_id": subj1_id,
                "date": d_str,
                "records": [
                    {"student_id": student1_id, "status": st1},
                    {"student_id": student2_id, "status": st2},
                ],
            },
            headers=teacher_hdr,
        )
        assert mark_res.status_code == 201, mark_res.text

    # 15. Duplicate Attendance Prevention
    dup_att = client.post(
        "/api/teacher/attendance",
        json={
            "class_id": class_id,
            "subject_id": subj1_id,
            "date": "2026-12-01",
            "records": [{"student_id": student1_id, "status": "present"}],
        },
        headers=teacher_hdr,
    )
    assert dup_att.status_code == 409

    # Update Attendance with authorization
    upd_att = client.put(
        "/api/teacher/attendance",
        json={
            "class_id": class_id,
            "subject_id": subj1_id,
            "date": "2026-12-04",
            "records": [
                {"student_id": student1_id, "status": "present"},  # now 4/4 = 100% -> green!
                {"student_id": student2_id, "status": "absent"},
            ],
        },
        headers=teacher_hdr,
    )
    assert upd_att.status_code == 200

    # 10. Attendance Calculation verification
    stu_dash = client.get("/api/student/dashboard", headers=student_hdr).json()
    assert stu_dash["overall"]["present"] == 4
    assert stu_dash["overall"]["absent"] == 0
    assert stu_dash["overall"]["total"] == 4
    assert stu_dash["overall"]["percentage"] == 100.0
    assert stu_dash["overall"]["indicator"] == "green"

    # Admin dashboard real DB stats
    adm_dash = client.get("/api/admin/dashboard", headers=admin_hdr).json()
    assert adm_dash["kpis"]["total_students"] == 2
    assert adm_dash["kpis"]["total_teachers"] == 1

    # 11. PDF Download
    pdf_res = client.get("/api/reports/pdf?report_type=student", headers=admin_hdr)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content[:4] == b"%PDF"

    # 12. Excel Export (Report + Students)
    xlsx_res = client.get("/api/reports/excel?report_type=subject", headers=teacher_hdr)
    assert xlsx_res.status_code == 200
    wb = load_workbook(BytesIO(xlsx_res.content))
    assert wb.active.title == "Attendance Report"

    stu_xlsx = client.get("/api/admin/students/export", headers=admin_hdr)
    assert stu_xlsx.status_code == 200

    # Excel Import test
    imp_wb = Workbook()
    imp_ws = imp_wb.active
    imp_ws.append(["Full Name", "Enrollment Number", "Roll Number", "Email", "Phone", "Branch Code", "Semester Number", "Section"])
    imp_ws.append(["Linus Torvalds", "ENR2026003", "CS03", "linus@smartattendance.edu", "9111111111", "CSE", 5, "A"])
    imp_buf = BytesIO()
    imp_wb.save(imp_buf)
    imp_buf.seek(0)
    imp_res = client.post(
        "/api/admin/students/import",
        files={"file": ("students.xlsx", imp_buf.read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=admin_hdr,
    )
    assert imp_res.status_code == 200
    assert imp_res.json()["imported"] == 1

    # 13 & 14. Role-Based Access & Unauthorized Access Prevention
    # Unauthenticated access rejected
    assert client.get("/api/admin/dashboard").status_code == 401
    # Student cannot access admin or teacher endpoints
    assert client.get("/api/admin/dashboard", headers=student_hdr).status_code == 403
    assert client.get("/api/teacher/dashboard", headers=student_hdr).status_code == 403
    # Student cannot request another student's report or teacher report
    assert client.get(f"/api/reports/data?report_type=student&student_id={student2_id}", headers=student_hdr).status_code == 403
    assert client.get("/api/reports/data?report_type=teacher", headers=student_hdr).status_code == 403
    # Teacher cannot access admin endpoints
    assert client.get("/api/admin/logs", headers=teacher_hdr).status_code == 403
    # Teacher cannot mark or view unassigned class/subject
    unauth_sheet = client.get(
        f"/api/teacher/attendance/sheet?class_id={cls_b_id}&subject_id={subj2_id}&date=2026-12-01",
        headers=teacher_hdr,
    )
    assert unauth_sheet.status_code == 403
    unauth_mark = client.post(
        "/api/teacher/attendance",
        json={
            "class_id": class_id,
            "subject_id": subj2_id,
            "date": "2026-12-01",
            "records": [{"student_id": student1_id, "status": "present"}],
        },
        headers=teacher_hdr,
    )
    assert unauth_mark.status_code == 403

    # Calendar & Notifications
    assert client.get("/api/student/calendar?month=2026-12", headers=student_hdr).status_code == 200
    assert client.get("/api/teacher/calendar?month=2026-12", headers=teacher_hdr).status_code == 200
    notifs = client.get("/api/notifications", headers=student_hdr).json()
    assert len(notifs["items"]) >= 1  # Approval + attendance update notifications
