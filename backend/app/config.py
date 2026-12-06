from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BASE_DIR / ".env"


class Settings(BaseSettings):
    APP_NAME: str = "Smart Attendance"
    APP_ENV: str = "development"
    DEBUG: bool = True

    HOST: str = "127.0.0.1"
    PORT: int = 8000

    DATABASE_URL: str = (
        "mysql+pymysql://smart_attendance_user:StrongPassword123!@127.0.0.1:3306/smart_attendance?charset=utf8mb4"
    )

    JWT_SECRET_KEY: str = "dev-only-change-this-secret-key-at-least-32-chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    ADMIN_FULL_NAME: str = "System Administrator"
    ADMIN_EMAIL: str = "admin@smartattendance.edu"
    ADMIN_PHONE: str = "6268271961"
    ADMIN_RECOVERY_EMAIL: str = "priyanshurathoud@gmail.com"
    ADMIN_PASSWORD: str = "Admin@12345"

    # OTP, SMS & Recovery Email Settings
    SMS_PROVIDER: str = "console"  # console | fast2sms | twilio
    FAST2SMS_API_KEY: str = ""
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_FROM_NUMBER: str = ""
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 465
    SMTP_USER: str = ""
    SMTP_APP_PASSWORD: str = ""
    OTP_EXPIRE_MINUTES: int = 5
    OTP_MAX_ATTEMPTS: int = 5

    DEFAULT_ATTENDANCE_THRESHOLD: int = 75
    NEAR_THRESHOLD_MARGIN: int = 5

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
