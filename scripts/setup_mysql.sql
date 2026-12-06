-- ==========================================================
-- SMART ATTENDANCE - MySQL Database Initialization Script
-- Run as MySQL root user:
--   mysql -u root -p < scripts/setup_mysql.sql
-- ==========================================================

CREATE DATABASE IF NOT EXISTS smart_attendance
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'smart_attendance_user'@'localhost'
  IDENTIFIED BY 'StrongPassword123!';

CREATE USER IF NOT EXISTS 'smart_attendance_user'@'127.0.0.1'
  IDENTIFIED BY 'StrongPassword123!';

GRANT ALL PRIVILEGES ON smart_attendance.* TO 'smart_attendance_user'@'localhost';
GRANT ALL PRIVILEGES ON smart_attendance.* TO 'smart_attendance_user'@'127.0.0.1';

FLUSH PRIVILEGES;
