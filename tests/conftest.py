import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use an isolated SQLite test database so tests run deterministically
TEST_DB_PATH = ROOT_DIR / "tests" / "test_smart_attendance.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-at-least-32-characters-long"
os.environ["ADMIN_EMAIL"] = "admin@smartattendance.edu"
os.environ["ADMIN_PHONE"] = "6268271961"
os.environ["ADMIN_RECOVERY_EMAIL"] = "priyanshurathoud@gmail.com"
os.environ["ADMIN_PASSWORD"] = "Admin@12345"
os.environ["APP_ENV"] = "development"
os.environ["SMS_PROVIDER"] = "console"

from app.config import get_settings

get_settings.cache_clear()

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    if TEST_DB_PATH.exists():
        try:
            TEST_DB_PATH.unlink()
        except OSError:
            pass
