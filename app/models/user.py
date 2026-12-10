"""User accounts.

A user owns exactly one VisitorSession - the bucket their assessments live in -
so history follows the account across browsers while the history service keeps
working in terms of session ids.
"""
from __future__ import annotations

from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def _now():
    return datetime.now(timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(254), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    visitor_session_id = db.Column(
        db.String(32),
        db.ForeignKey("visitor_sessions.id", ondelete="RESTRICT"),
        nullable=False, unique=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=_now)
    last_login_at = db.Column(db.DateTime)

    visitor_session = db.relationship("VisitorSession", backref=db.backref("user", uselist=False))

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def initial(self):
        return (self.name or self.email)[:1].upper()
