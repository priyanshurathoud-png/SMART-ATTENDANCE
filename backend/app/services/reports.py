from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Any, Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models import (
    Attendance,
    Branch,
    ClassRoom,
    Section,
    Semester,
    Student,
    StudentEnrollment,
    Subject,
    SystemSetting,
    Teacher,
    User,
)
from app.services.attendance_calc import compute_attendance_metrics
from app.services.audit import get_threshold_settings


def _get_institution_name(db: Session) -> str:
    row = (
        db.query(SystemSetting)
        .filter(SystemSetting.key == "institution_name")
        .first()
    )
    return row.value if row else "Smart Institute of Technology"


def build_report_data(
    db: Session,
    report_type: str,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    student_id: Optional[int] = None,
    teacher_id: Optional[int] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_dir: str = "desc",
    allowed_pairs: Optional[set[tuple[int, int]]] = None,
) -> dict[str, Any]:
    threshold, near_margin = get_threshold_settings(db)
    today = date.today()

    if report_type == "daily" and not start_date and not end_date:
        start_date = today
        end_date = today
    elif report_type == "weekly" and not start_date and not end_date:
        end_date = today
        start_date = today - timedelta(days=6)
    elif report_type == "monthly" and not start_date and not end_date:
        start_date = today.replace(day=1)
        end_date = today

    q = (
        db.query(
            Attendance,
            Student,
            ClassRoom,
            Subject,
            Teacher,
            User,
        )
        .join(Student, Attendance.student_id == Student.id)
        .join(ClassRoom, Attendance.class_id == ClassRoom.id)
        .join(Subject, Attendance.subject_id == Subject.id)
        .outerjoin(Teacher, Attendance.teacher_id == Teacher.id)
        .outerjoin(User, Teacher.user_id == User.id)
    )

    if start_date:
        q = q.filter(Attendance.date >= start_date)
    if end_date:
        q = q.filter(Attendance.date <= end_date)
    if class_id:
        q = q.filter(Attendance.class_id == class_id)
    if subject_id:
        q = q.filter(Attendance.subject_id == subject_id)
    if student_id:
        q = q.filter(Attendance.student_id == student_id)
    if teacher_id:
        q = q.filter(Attendance.teacher_id == teacher_id)
    if allowed_pairs is not None:
        if not allowed_pairs:
            return {
                "title": f"{report_type.title()} Attendance Report",
                "subtitle": "No assigned classes or subjects",
                "columns": [],
                "rows": [],
                "summary": {"total_records": 0, "present": 0, "absent": 0, "percentage": 0.0},
            }
        pair_filters = [
            and_(Attendance.class_id == cid, Attendance.subject_id == sid)
            for cid, sid in allowed_pairs
        ]
        q = q.filter(or_(*pair_filters))

    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Student.full_name.ilike(term),
                Student.enrollment_number.ilike(term),
                Student.roll_number.ilike(term),
                Subject.name.ilike(term),
                Subject.code.ilike(term),
                ClassRoom.name.ilike(term),
            )
        )

    records = q.order_by(Attendance.date.desc(), Student.roll_number.asc()).all()

    total_records = len(records)
    total_present = sum(1 for att, *_ in records if att.status == "present")
    overall_metrics = compute_attendance_metrics(
        total_present, total_records, threshold, near_margin
    )

    date_range_label = (
        f"{start_date.isoformat() if start_date else 'Start'} to "
        f"{end_date.isoformat() if end_date else 'Present'}"
    )

    if report_type in ("daily", "weekly"):
        columns = [
            {"key": "date", "label": "Date"},
            {"key": "enrollment_number", "label": "Enrollment No."},
            {"key": "roll_number", "label": "Roll No."},
            {"key": "student_name", "label": "Student Name"},
            {"key": "class_name", "label": "Class"},
            {"key": "subject_name", "label": "Subject"},
            {"key": "teacher_name", "label": "Marked By"},
            {"key": "status", "label": "Status"},
        ]
        rows = [
            {
                "date": att.date.isoformat(),
                "enrollment_number": stu.enrollment_number,
                "roll_number": stu.roll_number,
                "student_name": stu.full_name,
                "class_name": cls.name,
                "subject_name": f"{subj.code} - {subj.name}",
                "teacher_name": t_user.full_name if t_user else "Admin",
                "status": att.status.title(),
            }
            for att, stu, cls, subj, _t, t_user in records
        ]
    elif report_type == "monthly":
        grouped: dict[tuple[str, int], dict[str, Any]] = {}
        for att, stu, cls, subj, _t, _u in records:
            month_key = att.date.strftime("%Y-%m")
            gkey = (month_key, cls.id)
            if gkey not in grouped:
                grouped[gkey] = {
                    "month": month_key,
                    "class_name": cls.name,
                    "present": 0,
                    "absent": 0,
                    "total": 0,
                }
            grouped[gkey]["total"] += 1
            if att.status == "present":
                grouped[gkey]["present"] += 1
            else:
                grouped[gkey]["absent"] += 1
        columns = [
            {"key": "month", "label": "Month"},
            {"key": "class_name", "label": "Class"},
            {"key": "present", "label": "Present"},
            {"key": "absent", "label": "Absent"},
            {"key": "total", "label": "Total Records"},
            {"key": "percentage", "label": "Attendance %"},
            {"key": "status_label", "label": "Status"},
        ]
        rows = []
        for item in grouped.values():
            m = compute_attendance_metrics(
                item["present"], item["total"], threshold, near_margin
            )
            rows.append(
                {
                    "month": item["month"],
                    "class_name": item["class_name"],
                    "present": m["present"],
                    "absent": m["absent"],
                    "total": m["total"],
                    "percentage": m["percentage"],
                    "status_label": m["status_label"],
                }
            )
    elif report_type == "student":
        grouped_stu: dict[int, dict[str, Any]] = {}
        for att, stu, cls, _subj, _t, _u in records:
            if stu.id not in grouped_stu:
                grouped_stu[stu.id] = {
                    "enrollment_number": stu.enrollment_number,
                    "roll_number": stu.roll_number,
                    "student_name": stu.full_name,
                    "class_name": cls.name,
                    "present": 0,
                    "total": 0,
                }
            grouped_stu[stu.id]["total"] += 1
            if att.status == "present":
                grouped_stu[stu.id]["present"] += 1
        columns = [
            {"key": "enrollment_number", "label": "Enrollment No."},
            {"key": "roll_number", "label": "Roll No."},
            {"key": "student_name", "label": "Student Name"},
            {"key": "class_name", "label": "Class"},
            {"key": "present", "label": "Present"},
            {"key": "absent", "label": "Absent"},
            {"key": "total", "label": "Total"},
            {"key": "percentage", "label": "Percentage %"},
            {"key": "status_label", "label": "Status"},
        ]
        rows = []
        for item in grouped_stu.values():
            m = compute_attendance_metrics(
                item["present"], item["total"], threshold, near_margin
            )
            rows.append(
                {
                    **item,
                    "absent": m["absent"],
                    "percentage": m["percentage"],
                    "status_label": m["status_label"],
                }
            )
    elif report_type == "subject":
        grouped_subj: dict[int, dict[str, Any]] = {}
        for att, _stu, _cls, subj, _t, _u in records:
            if subj.id not in grouped_subj:
                grouped_subj[subj.id] = {
                    "subject_code": subj.code,
                    "subject_name": subj.name,
                    "present": 0,
                    "total": 0,
                }
            grouped_subj[subj.id]["total"] += 1
            if att.status == "present":
                grouped_subj[subj.id]["present"] += 1
        columns = [
            {"key": "subject_code", "label": "Subject Code"},
            {"key": "subject_name", "label": "Subject Name"},
            {"key": "present", "label": "Present"},
            {"key": "absent", "label": "Absent"},
            {"key": "total", "label": "Total Records"},
            {"key": "percentage", "label": "Percentage %"},
            {"key": "status_label", "label": "Status"},
        ]
        rows = []
        for item in grouped_subj.values():
            m = compute_attendance_metrics(
                item["present"], item["total"], threshold, near_margin
            )
            rows.append(
                {
                    **item,
                    "absent": m["absent"],
                    "percentage": m["percentage"],
                    "status_label": m["status_label"],
                }
            )
    elif report_type == "class":
        grouped_cls: dict[int, dict[str, Any]] = {}
        for att, _stu, cls, _subj, _t, _u in records:
            if cls.id not in grouped_cls:
                grouped_cls[cls.id] = {
                    "class_name": cls.name,
                    "academic_year": cls.academic_year,
                    "present": 0,
                    "total": 0,
                }
            grouped_cls[cls.id]["total"] += 1
            if att.status == "present":
                grouped_cls[cls.id]["present"] += 1
        columns = [
            {"key": "class_name", "label": "Class Name"},
            {"key": "academic_year", "label": "Academic Year"},
            {"key": "present", "label": "Present"},
            {"key": "absent", "label": "Absent"},
            {"key": "total", "label": "Total Records"},
            {"key": "percentage", "label": "Percentage %"},
            {"key": "status_label", "label": "Status"},
        ]
        rows = []
        for item in grouped_cls.values():
            m = compute_attendance_metrics(
                item["present"], item["total"], threshold, near_margin
            )
            rows.append(
                {
                    **item,
                    "absent": m["absent"],
                    "percentage": m["percentage"],
                    "status_label": m["status_label"],
                }
            )
    else:  # teacher
        grouped_t: dict[str, dict[str, Any]] = {}
        for att, _stu, _cls, _subj, t, t_user in records:
            t_key = str(t.id) if t else "admin"
            if t_key not in grouped_t:
                grouped_t[t_key] = {
                    "employee_id": t.employee_id if t else "ADMIN",
                    "teacher_name": t_user.full_name if t_user else "System Admin",
                    "department": t.department if t else "Administration",
                    "sessions": set(),
                    "present": 0,
                    "total": 0,
                }
            grouped_t[t_key]["sessions"].add((att.class_id, att.subject_id, att.date))
            grouped_t[t_key]["total"] += 1
            if att.status == "present":
                grouped_t[t_key]["present"] += 1
        columns = [
            {"key": "employee_id", "label": "Employee ID"},
            {"key": "teacher_name", "label": "Teacher Name"},
            {"key": "department", "label": "Department"},
            {"key": "sessions_conducted", "label": "Sessions Marked"},
            {"key": "present", "label": "Present"},
            {"key": "absent", "label": "Absent"},
            {"key": "percentage", "label": "Percentage %"},
        ]
        rows = []
        for item in grouped_t.values():
            m = compute_attendance_metrics(
                item["present"], item["total"], threshold, near_margin
            )
            rows.append(
                {
                    "employee_id": item["employee_id"],
                    "teacher_name": item["teacher_name"],
                    "department": item["department"],
                    "sessions_conducted": len(item["sessions"]),
                    "present": m["present"],
                    "absent": m["absent"],
                    "percentage": m["percentage"],
                }
            )

    if sort_by and rows and sort_by in rows[0]:
        reverse = sort_dir.lower() == "desc"
        rows.sort(key=lambda r: (r.get(sort_by) is None, r.get(sort_by)), reverse=reverse)

    return {
        "institution": _get_institution_name(db),
        "title": f"{report_type.title()} Attendance Report",
        "subtitle": f"Period: {date_range_label} | Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "columns": columns,
        "rows": rows,
        "summary": {
            "total_records": overall_metrics["total"],
            "present": overall_metrics["present"],
            "absent": overall_metrics["absent"],
            "percentage": overall_metrics["percentage"],
            "threshold": threshold,
        },
    }


def generate_pdf_report(report: dict[str, Any]) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=16,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    cell_style = ParagraphStyle(
        "CellText",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#1E293B"),
    )
    header_style = ParagraphStyle(
        "HeaderText",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )

    elements = [
        Paragraph(f"{report.get('institution', 'Smart Attendance')} — {report['title']}", title_style),
        Paragraph(report["subtitle"], subtitle_style),
    ]

    summary = report.get("summary", {})
    summary_text = (
        f"Total Records: <b>{summary.get('total_records', 0)}</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"Present: <b>{summary.get('present', 0)}</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"Absent: <b>{summary.get('absent', 0)}</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"Overall Attendance: <b>{summary.get('percentage', 0)}%</b>"
    )
    elements.append(Paragraph(summary_text, subtitle_style))
    elements.append(Spacer(1, 4))

    cols = report.get("columns", [])
    rows = report.get("rows", [])

    if not cols or not rows:
        elements.append(Paragraph("No attendance records matched the selected filters.", styles["Normal"]))
    else:
        table_data = [[Paragraph(c["label"], header_style) for c in cols]]
        for r in rows:
            table_data.append(
                [Paragraph(str(r.get(c["key"], "")), cell_style) for c in cols]
            )

        avail_width = landscape(A4)[0] - 28 * mm
        col_widths = [avail_width / len(cols)] * len(cols)
        table = Table(table_data, colWidths=col_widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(table)

    doc.build(elements)
    buffer.seek(0)
    return buffer.getvalue()


def generate_excel_report(report: dict[str, Any]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance Report"

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    title_font = Font(color="0F172A", bold=True, size=14)
    sub_font = Font(color="475569", size=10)

    ws["A1"] = f"{report.get('institution', 'Smart Attendance')} - {report['title']}"
    ws["A1"].font = title_font
    ws["A2"] = report["subtitle"]
    ws["A2"].font = sub_font

    summary = report.get("summary", {})
    ws["A3"] = (
        f"Total Records: {summary.get('total_records', 0)} | "
        f"Present: {summary.get('present', 0)} | "
        f"Absent: {summary.get('absent', 0)} | "
        f"Attendance %: {summary.get('percentage', 0)}%"
    )
    ws["A3"].font = Font(bold=True, color="1D4ED8", size=10)

    cols = report.get("columns", [])
    rows = report.get("rows", [])
    start_row = 5

    for idx, col in enumerate(cols, start=1):
        cell = ws.cell(row=start_row, column=idx, value=col["label"])
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")

    for r_idx, row in enumerate(rows, start=start_row + 1):
        for c_idx, col in enumerate(cols, start=1):
            ws.cell(row=r_idx, column=c_idx, value=row.get(col["key"], ""))

    for idx in range(1, max(1, len(cols)) + 1):
        col_letter = get_column_letter(idx)
        max_len = 12
        for r in range(start_row, len(rows) + start_row + 1):
            val = ws.cell(row=r, column=idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)) + 3)
        ws.column_dimensions[col_letter].width = min(max_len, 42)

    out = BytesIO()
    wb.save(out)
    out.seek(0)
    return out.getvalue()


def export_students_excel(students: list[Student]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Students"

    headers = [
        "Full Name",
        "Enrollment Number",
        "Roll Number",
        "Email",
        "Phone",
        "Branch Code",
        "Semester Number",
        "Section",
        "Verified",
    ]
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    for col_idx, h in enumerate(headers, start=1):
        c = ws.cell(row=1, column=col_idx, value=h)
        c.fill = header_fill
        c.font = header_font

    for r_idx, s in enumerate(students, start=2):
        ws.cell(row=r_idx, column=1, value=s.full_name)
        ws.cell(row=r_idx, column=2, value=s.enrollment_number)
        ws.cell(row=r_idx, column=3, value=s.roll_number)
        ws.cell(row=r_idx, column=4, value=s.email)
        ws.cell(row=r_idx, column=5, value=s.phone or "")
        ws.cell(row=r_idx, column=6, value=s.branch.code if s.branch else "")
        ws.cell(row=r_idx, column=7, value=s.semester.number if s.semester else "")
        ws.cell(row=r_idx, column=8, value=s.section.name if s.section else "")
        ws.cell(row=r_idx, column=9, value="Yes" if s.is_verified else "No")

    for idx in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(idx)].width = 20

    out = BytesIO()
    wb.save(out)
    out.seek(0)
    return out.getvalue()


def import_students_excel(file_bytes: bytes, db: Session) -> dict[str, Any]:
    wb = load_workbook(BytesIO(file_bytes), data_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        return {"imported": 0, "skipped": 0, "errors": ["Excel sheet has no data rows."]}

    branches = {b.code.strip().upper(): b for b in db.query(Branch).all()}
    branches_by_name = {b.name.strip().lower(): b for b in db.query(Branch).all()}
    semesters = {s.number: s for s in db.query(Semester).all()}
    sections = {sec.name.strip().upper(): sec for sec in db.query(Section).all()}

    imported = 0
    skipped = 0
    errors: list[str] = []

    for row_num, raw in enumerate(rows[1:], start=2):
        if not raw or all(v is None or str(v).strip() == "" for v in raw):
            continue
        try:
            full_name = str(raw[0] or "").strip()
            enrollment_no = str(raw[1] or "").strip()
            roll_no = str(raw[2] or "").strip()
            email = str(raw[3] or "").strip().lower()
            phone = str(raw[4] or "").strip() if len(raw) > 4 and raw[4] is not None else ""
            branch_val = str(raw[5] or "").strip() if len(raw) > 5 else ""
            sem_val = raw[6] if len(raw) > 6 else None
            sec_val = str(raw[7] or "").strip().upper() if len(raw) > 7 else ""

            if not (full_name and enrollment_no and roll_no and email and branch_val and sem_val and sec_val):
                skipped += 1
                errors.append(f"Row {row_num}: Missing required fields.")
                continue

            branch = branches.get(branch_val.upper()) or branches_by_name.get(branch_val.lower())
            if not branch:
                skipped += 1
                errors.append(f"Row {row_num}: Unknown branch '{branch_val}'.")
                continue

            try:
                sem_num = int(str(sem_val).strip())
            except ValueError:
                skipped += 1
                errors.append(f"Row {row_num}: Invalid semester '{sem_val}'.")
                continue

            semester = semesters.get(sem_num)
            if not semester:
                skipped += 1
                errors.append(f"Row {row_num}: Semester {sem_num} does not exist.")
                continue

            section = sections.get(sec_val)
            if not section:
                skipped += 1
                errors.append(f"Row {row_num}: Section '{sec_val}' does not exist.")
                continue

            if db.query(Student).filter(Student.enrollment_number == enrollment_no).first():
                skipped += 1
                errors.append(f"Row {row_num}: Duplicate enrollment number '{enrollment_no}'.")
                continue

            if (
                db.query(Student)
                .filter(
                    Student.branch_id == branch.id,
                    Student.semester_id == semester.id,
                    Student.section_id == section.id,
                    Student.roll_number == roll_no,
                )
                .first()
            ):
                skipped += 1
                errors.append(
                    f"Row {row_num}: Conflicting roll number '{roll_no}' in {branch.code} Sem {sem_num}-{section.name}."
                )
                continue

            student = Student(
                full_name=full_name,
                enrollment_number=enrollment_no,
                roll_number=roll_no,
                email=email,
                phone=phone or None,
                branch_id=branch.id,
                semester_id=semester.id,
                section_id=section.id,
                is_verified=False,
            )
            db.add(student)
            db.flush()

            # Auto-enroll in matching class if one exists
            matching_class = (
                db.query(ClassRoom)
                .filter(
                    ClassRoom.branch_id == branch.id,
                    ClassRoom.semester_id == semester.id,
                    ClassRoom.section_id == section.id,
                )
                .first()
            )
            if matching_class:
                db.add(StudentEnrollment(student_id=student.id, class_id=matching_class.id))

            imported += 1
        except Exception as exc:
            skipped += 1
            errors.append(f"Row {row_num}: {exc}")

    db.commit()
    return {"imported": imported, "skipped": skipped, "errors": errors[:25]}
