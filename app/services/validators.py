"""Server-side validation rules (the browser also validates, but the server is the authority)."""
import io
import re
import uuid
from datetime import date
from pathlib import Path

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from ..config import settings

NAME_RE = re.compile(r"[^\W\d_](?:[^\W\d_]|[ .'\-]){1,59}")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"03\d{9}")
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class ValidationFailed(Exception):
    """Carries field-specific error messages back to the form."""

    def __init__(self, errors: dict[str, str]):
        super().__init__("Validation failed")
        self.errors = errors


def validate_name(value: str) -> str | None:
    value = " ".join(value.split())
    if len(value) < 2:
        return "Full name must be at least 2 characters."
    if len(value) > 60 or not NAME_RE.fullmatch(value):
        return "Use letters, spaces, dots, apostrophes or hyphens only (max 60 characters)."
    return None


def validate_email(value: str) -> str | None:
    if not value:
        return "Email address is required."
    if len(value) > 120 or not EMAIL_RE.fullmatch(value):
        return "Enter a valid email address, for example name@university.edu."
    return None


def normalize_phone(value: str) -> str:
    value = re.sub(r"[\s\-()]", "", value or "")
    if value.startswith("+92"):
        value = "0" + value[3:]
    return value


def validate_phone(value: str) -> str | None:
    if not value:
        return None  # phone is optional
    if not PHONE_RE.fullmatch(value):
        return "Enter a Pakistani mobile number such as 03001234567."
    return None


def validate_password(password: str, email: str = "", name: str = "") -> str | None:
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if len(password) > 64 or len(password.encode("utf-8")) > 72:
        return "Password must be 64 characters or fewer."
    if re.search(r"\s", password):
        return "Password cannot contain spaces."
    if not re.search(r"[a-z]", password):
        return "Add at least one lowercase letter."
    if not re.search(r"[A-Z]", password):
        return "Add at least one uppercase letter."
    if not re.search(r"\d", password):
        return "Add at least one number."
    if not re.search(r"[^A-Za-z0-9]", password):
        return "Add at least one special character, for example ! @ # $."
    local = email.split("@")[0].lower() if email else ""
    if local and len(local) >= 4 and local in password.lower():
        return "Password must not contain your email name."
    return None


def parse_event_date(value: str) -> tuple[date | None, str | None]:
    try:
        d = date.fromisoformat(value)
    except (ValueError, TypeError):
        return None, "Choose a valid date."
    if d > date.today():
        return None, "The date cannot be in the future."
    if (date.today() - d).days > 365 * 2:
        return None, "The date cannot be more than two years ago."
    return d, None


async def read_image_upload(upload: UploadFile | None) -> Image.Image | None:
    """Validate an uploaded photo (size, real image, allowed format). Returns a PIL image or None."""
    if upload is None or not upload.filename:
        return None
    data = await upload.read()
    if not data:
        return None
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ValidationFailed({"photo": f"The photo must be smaller than {settings.max_upload_mb} MB."})
    try:
        probe = Image.open(io.BytesIO(data))
        probe.verify()
        img = Image.open(io.BytesIO(data))
        if img.format not in ALLOWED_FORMATS:
            raise ValidationFailed({"photo": "Only JPG, PNG or WebP photos are allowed."})
        img.load()
    except ValidationFailed:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValidationFailed({"photo": "This file is not a valid image. Upload a JPG, PNG or WebP photo."})
    return img.convert("RGB")


def save_image(img: Image.Image) -> str:
    """Resize (max 1280px) and store as JPEG with a random name. Returns the path relative to /static/uploads."""
    img = img.copy()
    img.thumbnail((1280, 1280))
    name = f"{uuid.uuid4().hex}.jpg"
    img.save(Path(settings.upload_dir) / name, "JPEG", quality=88, optimize=True)
    return name
