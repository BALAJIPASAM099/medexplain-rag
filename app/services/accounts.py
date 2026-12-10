"""Account registration and sign-in."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models import User, VisitorSession
from app.utils.validation import ValidationError


# Checked against when the email is unknown, so a miss costs the same time as
# a wrong password and the response does not reveal which emails are registered.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def find_by_email(email):
    return User.query.filter(User.email == email).first()


def register(name, email, password):
    """Create a user and the history bucket they own."""
    if find_by_email(email) is not None:
        raise ValidationError("An account with that email already exists. Try signing in.", "email")

    bucket = VisitorSession(id=uuid.uuid4().hex)
    user = User(name=name, email=email, visitor_session=bucket)
    user.set_password(password)
    db.session.add_all([bucket, user])
    try:
        db.session.commit()
    except IntegrityError:  # two registrations raced for the same email
        db.session.rollback()
        raise ValidationError("An account with that email already exists. Try signing in.", "email") from None
    return user


def authenticate(email, password):
    """Return the user for valid credentials, else None."""
    user = find_by_email(email)
    if user is None:
        check_password_hash(_DUMMY_HASH, password)
        return None
    if not user.check_password(password):
        return None
    user.last_login_at = datetime.now(timezone.utc)
    db.session.commit()
    return user
