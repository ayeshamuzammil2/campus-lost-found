"""Application settings, loaded from environment variables / the .env file."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _load_secret_key() -> str:
    """Use SECRET_KEY from .env, otherwise create one once and keep it in .secret_key."""
    value = os.getenv("SECRET_KEY", "").strip()
    if value:
        return value
    key_file = BASE_DIR / ".secret_key"
    if key_file.exists():
        return key_file.read_text().strip()
    value = secrets.token_hex(32)
    key_file.write_text(value)
    return value


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5433/lostfound")
    secret_key: str = _load_secret_key()
    admin_email: str = os.getenv("ADMIN_EMAIL", "admin@campus.edu").strip().lower()
    admin_password: str = os.getenv("ADMIN_PASSWORD", "Admin@12345")
    admin_name: str = os.getenv("ADMIN_NAME", "Campus Security Office")
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8000"))
    embedding_backend: str = os.getenv("EMBEDDING_BACKEND", "clip").strip().lower()

    sql_dir: Path = BASE_DIR / "db" / "init"
    upload_dir: Path = BASE_DIR / "app" / "static" / "uploads"
    max_upload_mb: int = 5
    session_hours: int = 8
    max_failed_logins: int = 5
    lock_minutes: int = 15


settings = Settings()
settings.upload_dir.mkdir(parents=True, exist_ok=True)
