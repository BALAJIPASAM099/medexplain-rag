"""Server-side request validation.

Parsers return cleaned values or raise ValidationError, which the API error
handler turns into a 400 with a message that is safe to show the user.
"""
from __future__ import annotations

import re

import config


RECORD_ID = re.compile(r"^[0-9a-f]{32}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
PROFILE_FIELDS = ("age", "gender", "blood_pressure", "cholesterol",
                  "conditions", "allergies", "pregnant")
PROFILE_CHOICES = {
    "gender": {"female", "male"},
    "blood_pressure": {"low", "normal", "high"},
    "cholesterol": {"low", "normal", "high"},
}
TRUTHY = {"1", "true", "on", "yes"}


class ValidationError(ValueError):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.message = message
        self.field = field


def clean_message(raw):
    message = str(raw or "").strip()
    if len(message) > config.MAX_MESSAGE_CHARS:
        raise ValidationError(
            f"That description is too long. Please keep it under {config.MAX_MESSAGE_CHARS} characters.",
            "message",
        )
    return message


def clean_profile(raw):
    """Normalise the optional 'about you' fields; reject values that make no sense."""
    if not isinstance(raw, dict):
        raise ValidationError("Profile must be an object.", "profile")

    profile = {}

    age = raw.get("age")
    if age not in (None, ""):
        try:
            age = int(float(age))
        except (TypeError, ValueError):
            raise ValidationError("Age must be a number.", "age") from None
        if not 0 <= age <= 120:
            raise ValidationError("Age must be between 0 and 120.", "age")
        profile["age"] = age

    for field, choices in PROFILE_CHOICES.items():
        value = str(raw.get(field) or "").strip()
        if not value:
            continue
        if value.lower() not in choices:
            raise ValidationError(f"Unrecognised value for {field.replace('_', ' ')}.", field)
        profile[field] = value.title()

    for field in ("conditions", "allergies"):
        value = str(raw.get(field) or "").strip()
        if len(value) > 300:
            raise ValidationError(f"Please shorten the {field} field.", field)
        if value:
            profile[field] = value

    pregnant = raw.get("pregnant")
    profile["pregnant"] = pregnant is True or str(pregnant).strip().lower() in TRUTHY
    return profile


def clean_uploads(storages):
    """Read image uploads into (filename, mimetype, bytes), enforcing count and type."""
    uploads = []
    for storage in storages:
        if not storage or not storage.filename:
            continue
        if len(uploads) >= config.MAX_IMAGES:
            raise ValidationError(f"Attach at most {config.MAX_IMAGES} images per message.", "images")
        mimetype = (storage.mimetype or "").lower()
        if mimetype not in config.ALLOWED_IMAGE_TYPES:
            allowed = ", ".join(sorted(t.split("/")[1].upper() for t in config.ALLOWED_IMAGE_TYPES))
            raise ValidationError(
                f"“{storage.filename}” is not a supported image. Use one of: {allowed}.", "images")
        payload = storage.read()
        if not payload:
            raise ValidationError(f"“{storage.filename}” is empty.", "images")
        uploads.append((storage.filename, mimetype, payload))
    return uploads


def clean_record_id(raw):
    """History ids are 32 hex chars; anything else cannot exist."""
    value = str(raw or "")
    return value if RECORD_ID.match(value) else None


def clean_triage_level(raw):
    value = str(raw or "").strip().lower()
    if not value:
        return None
    if value not in config.TRIAGE_LEVELS:
        raise ValidationError("Unknown triage level.", "level")
    return value


def clean_limit(raw, default=100, maximum=500):
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationError("limit must be a whole number.", "limit") from None
    if value < 1:
        raise ValidationError("limit must be at least 1.", "limit")
    return min(value, maximum)


def clean_note(raw):
    note = str(raw or "").strip()
    if len(note) > config.MAX_NOTE_CHARS:
        raise ValidationError(f"Notes are limited to {config.MAX_NOTE_CHARS} characters.", "note")
    return note


def clean_registration(form):
    """Validate the register form. Returns (cleaned, errors keyed by field)."""
    errors = {}

    name = " ".join(str(form.get("name") or "").split())
    if not name:
        errors["name"] = "Enter your name."
    elif len(name) > 80:
        errors["name"] = "Name must be 80 characters or fewer."

    email = str(form.get("email") or "").strip().lower()
    if not email:
        errors["email"] = "Enter your email address."
    elif len(email) > 254 or not EMAIL.match(email):
        errors["email"] = "Enter a valid email address, like name@example.com."

    password = str(form.get("password") or "")
    if len(password) < config.MIN_PASSWORD_CHARS:
        errors["password"] = f"Use at least {config.MIN_PASSWORD_CHARS} characters."
    elif len(password) > config.MAX_PASSWORD_CHARS:
        errors["password"] = f"Use at most {config.MAX_PASSWORD_CHARS} characters."
    elif password.isdigit() or password.isalpha():
        errors["password"] = "Mix letters with at least one number or symbol."

    if not errors.get("password") and str(form.get("confirm") or "") != password:
        errors["confirm"] = "The two passwords do not match."

    return {"name": name, "email": email, "password": password}, errors
