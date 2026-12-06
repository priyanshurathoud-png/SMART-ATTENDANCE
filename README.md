# SMART ATTENDANCE — College Attendance Management System

A commercial-grade, desktop-only College Attendance Management System built with **FastAPI**, **SQLAlchemy**, **MySQL**, **Bootstrap 5**, **Chart.js**, **ReportLab**, and **OpenPyXL**.

## Key Features

- **Desktop-Only SaaS Interface**: Optimized for `1366x768`, `1440x900`, and `1920x1080` displays (`>= 1024px` width enforced with an unsupported-screen guard on smaller viewports).
- **Three Independent Portals & Roles**:
  - **Admin**: Full institutional control — dashboard analytics, student & teacher CRUD, Excel import/export, registration approvals, branch/semester/section/class/subject management, teacher-class-subject assignments, holiday scheduling, all-attendance audit, 7 report types, announcements, activity logs, and threshold settings.
  - **Teacher**: Self-registration (requires Admin approval), assigned class/subject scoping, mark/edit attendance with duplicate prevention & confirmation, student lists, attendance history, interactive calendar, and PDF/Excel reports.
  - **Student**: Self-registration verified against Admin student records + Admin approval, personal attendance dashboard, subject-wise color-coded indicators (Green/Yellow/Red based on 75% default threshold), interactive calendar, history, and personal PDF/Excel downloads.
- **Security**: Bcrypt password hashing, JWT authentication, strict backend Role-Based Access Control (RBAC), and resource ownership validation on every protected endpoint.

---

## Project Structure

```text
SMART-ATTENDANCE/
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   ├── js/ (api.js, ui.js, auth.js, admin.js, teacher.js, student.js)
│   ├── assets/logo.svg
│   └── pages/ (admin.html, teacher.html, student.html)
├── backend/
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── auth/
│       ├── database/
│       ├── models/
│       ├── schemas/
│       ├── services/
│       └── routes/
├── migrations/
├── reports/
├── scripts/setup_mysql.sql
├── tests/
├── alembic.ini
├── requirements.txt
└── .env.example
```

---

## Windows Installation & Startup Guide

### 1. Prerequisites
- **Python 3.11 or 3.12** ([python.org](https://www.python.org/downloads/windows/) or `winget install Python.Python.3.12`)
- **MySQL Server 8.0+** ([dev.mysql.com](https://dev.mysql.com/downloads/mysql/))

### 2. Configure MySQL Database
Start the MySQL service and run the initialization script as `root`:

```powershell
mysql -u root -p < scripts/setup_mysql.sql
```

This creates the `smart_attendance` database (`utf8mb4`) and grants privileges to `smart_attendance_user`.

### 3. Configure Environment Variables
Copy `.env.example` to `.env` in the project root and set strong credentials:

```powershell
Copy-Item .env.example .env
```

Update `DATABASE_URL`, `JWT_SECRET_KEY`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD` inside `.env`.

### 4. Create Virtual Environment & Install Dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 5. Run Database Migrations

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### 6. Start the Application Server

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Open your desktop browser (`>= 1024px` wide) at:
- **Application Portal**: `http://127.0.0.1:8000`
- **Interactive API Docs (Swagger)**: `http://127.0.0.1:8000/docs`

Sign in as Admin using the `ADMIN_EMAIL` and `ADMIN_PASSWORD` configured in `.env` (defaults in `.env.example`: `admin@smartattendance.edu` / `Admin@12345`).

---

## Running Automated Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

> **Windows Note:** Invoking tools via `.\.venv\Scripts\python.exe -m <module>` avoids Windows Application Control blocks that sometimes affect generated `.exe` shims inside `.venv\Scripts\`.
