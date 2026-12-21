"""Registration, login (with lockout) and profile / password changes."""
import math

import bcrypt
import psycopg

from ..config import settings
from ..database import db
from .validators import (ValidationFailed, normalize_phone, validate_email, validate_name,
                         validate_password, validate_phone)

_DUMMY_HASH = bcrypt.hashpw(b"timing-equaliser", bcrypt.gensalt())


class AuthService:
    @staticmethod
    def hash_password(password: str) -> str:
        return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")

    @staticmethod
    def _check(password: str, hashed: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("ascii"))
        except ValueError:
            return False

    # ---- registration ----------------------------------------------------------------------
    def register(self, full_name: str, email: str, phone: str, password: str, confirm: str) -> int:
        full_name = " ".join((full_name or "").split())
        email = (email or "").strip().lower()
        phone = normalize_phone(phone or "")
        errors: dict[str, str] = {}
        if msg := validate_name(full_name):
            errors["full_name"] = msg
        if msg := validate_email(email):
            errors["email"] = msg
        if msg := validate_phone(phone):
            errors["phone"] = msg
        if msg := validate_password(password or "", email, full_name):
            errors["password"] = msg
        elif password != confirm:
            errors["confirm"] = "Passwords do not match."
        if errors:
            raise ValidationFailed(errors)

        try:
            row = db.fetch_one(
                "INSERT INTO users (full_name, email, password_hash, phone, role) "
                "VALUES (%s, %s, %s, %s, 'student') RETURNING user_id",
                (full_name, email, self.hash_password(password), phone or None))
        except psycopg.errors.UniqueViolation:
            raise ValidationFailed({"email": "An account with this email already exists. Try signing in."})
        return row["user_id"]

    # ---- login -----------------------------------------------------------------------------
    def authenticate(self, email: str, password: str) -> tuple[dict | None, str | None]:
        email = (email or "").strip().lower()
        generic = "Incorrect email or password."
        with db.connection() as conn:
            user = conn.execute("SELECT * FROM users WHERE lower(email) = %s FOR UPDATE", (email,)).fetchone()
            if not user:
                self._check(password or "", _DUMMY_HASH.decode())  # keep timing similar
                return None, generic
            if not user["is_active"]:
                return None, "This account has been deactivated. Please contact the administrator."
            now = conn.execute("SELECT now() AS n").fetchone()["n"]
            if user["locked_until"] and user["locked_until"] > now:
                minutes = max(1, math.ceil((user["locked_until"] - now).total_seconds() / 60))
                return None, f"Too many failed attempts. Try again in {minutes} minute(s)."
            if not self._check(password or "", user["password_hash"]):
                attempts = user["failed_attempts"] + 1
                if attempts >= settings.max_failed_logins:
                    conn.execute("UPDATE users SET failed_attempts = 0, locked_until = now() + make_interval(mins => %s) "
                                 "WHERE user_id = %s", (settings.lock_minutes, user["user_id"]))
                    return None, (f"Too many failed attempts. This account is locked for "
                                  f"{settings.lock_minutes} minutes.")
                conn.execute("UPDATE users SET failed_attempts = %s WHERE user_id = %s", (attempts, user["user_id"]))
                return None, generic
            conn.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL, last_login = now() "
                         "WHERE user_id = %s", (user["user_id"],))
            return user, None

    # ---- profile ---------------------------------------------------------------------------
    def get_user(self, user_id: int) -> dict | None:
        return db.fetch_one("SELECT user_id, full_name, email, phone, role, is_active, created_at, last_login "
                            "FROM users WHERE user_id = %s", (user_id,))

    def update_profile(self, user_id: int, full_name: str, phone: str) -> None:
        full_name = " ".join((full_name or "").split())
        phone = normalize_phone(phone or "")
        errors = {}
        if msg := validate_name(full_name):
            errors["full_name"] = msg
        if msg := validate_phone(phone):
            errors["phone"] = msg
        if errors:
            raise ValidationFailed(errors)
        db.execute("UPDATE users SET full_name = %s, phone = %s WHERE user_id = %s", (full_name, phone or None, user_id))

    def change_password(self, user_id: int, current: str, new: str, confirm: str) -> None:
        user = db.fetch_one("SELECT email, full_name, password_hash FROM users WHERE user_id = %s", (user_id,))
        errors = {}
        if not self._check(current or "", user["password_hash"]):
            errors["current"] = "Your current password is incorrect."
        if msg := validate_password(new or "", user["email"], user["full_name"]):
            errors["new"] = msg
        elif new == current:
            errors["new"] = "Choose a password different from the current one."
        elif new != confirm:
            errors["confirm"] = "Passwords do not match."
        if errors:
            raise ValidationFailed(errors)
        db.execute("UPDATE users SET password_hash = %s WHERE user_id = %s", (self.hash_password(new), user_id))

    # ---- admin bootstrap -------------------------------------------------------------------
    def ensure_admin(self) -> None:
        exists = db.fetch_one("SELECT 1 AS ok FROM users WHERE lower(email) = %s", (settings.admin_email,))
        if not exists:
            db.execute("INSERT INTO users (full_name, email, password_hash, role) VALUES (%s, %s, %s, 'admin')",
                       (settings.admin_name, settings.admin_email, self.hash_password(settings.admin_password)))
