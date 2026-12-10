"""Persistence models for assessment history.

    VisitorSession 1 ── * Assessment 1 ── * AssessmentSymptom

There are no user accounts (the project brief does not call for them), so a
VisitorSession is an anonymous browser identity carried in a signed cookie.
Queryable fields are real columns; the full pipeline output is kept as JSON so
a detail view or report can replay the complete explanation.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

import config
from app.extensions import db


def _uuid():
    return uuid.uuid4().hex


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    """SQLite drops tzinfo on the way back; every stored value is UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat(timespec="seconds")


class VisitorSession(db.Model):
    __tablename__ = "visitor_sessions"

    id = db.Column(db.String(32), primary_key=True, default=_uuid)
    created_at = db.Column(db.DateTime, nullable=False, default=_now)
    last_seen_at = db.Column(db.DateTime, nullable=False, default=_now, onupdate=_now)

    assessments = db.relationship(
        "Assessment", back_populates="session",
        cascade="all, delete-orphan", passive_deletes=True, lazy="dynamic",
    )


class Assessment(db.Model):
    __tablename__ = "assessments"
    __table_args__ = (
        CheckConstraint(
            "triage_level IN ({})".format(", ".join(f"'{level}'" for level in config.TRIAGE_LEVELS)),
            name="ck_assessment_triage_level",
        ),
        CheckConstraint("source IN ('chat', 'checker')", name="ck_assessment_source"),
        Index("ix_assessment_session_created", "session_id", "created_at"),
        Index("ix_assessment_session_triage", "session_id", "triage_level"),
    )

    id = db.Column(db.String(32), primary_key=True, default=_uuid)
    session_id = db.Column(
        db.String(32),
        db.ForeignKey("visitor_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=_now, onupdate=_now)

    message = db.Column(db.Text, nullable=False)
    source = db.Column(db.String(16), nullable=False, default="chat")
    triage_level = db.Column(db.String(16), nullable=False, default="routine")
    top_condition = db.Column(db.String(120))
    top_score = db.Column(db.Float)
    has_images = db.Column(db.Boolean, nullable=False, default=False)
    elapsed_ms = db.Column(db.Integer)
    note = db.Column(db.String(config.MAX_NOTE_CHARS), nullable=False, default="")
    payload = db.Column(db.JSON, nullable=False)

    session = db.relationship("VisitorSession", back_populates="assessments")
    symptoms = db.relationship(
        "AssessmentSymptom", back_populates="assessment",
        cascade="all, delete-orphan", passive_deletes=True,
        order_by="AssessmentSymptom.position",
    )

    def to_summary(self):
        return {
            "id": self.id,
            "created_at": _iso(self.created_at),
            "message": self.message,
            "source": self.source,
            "symptoms": [item.name for item in self.symptoms],
            "triage_level": self.triage_level,
            "top_condition": self.top_condition,
            "top_score": self.top_score,
            "has_images": self.has_images,
            "note": self.note,
        }

    def to_detail(self):
        return {**self.to_summary(), "updated_at": _iso(self.updated_at), "payload": self.payload}


class AssessmentSymptom(db.Model):
    __tablename__ = "assessment_symptoms"
    __table_args__ = (
        UniqueConstraint("assessment_id", "name", name="uq_assessment_symptom"),
        Index("ix_symptom_name", "name"),
    )

    id = db.Column(db.Integer, primary_key=True)
    assessment_id = db.Column(
        db.String(32),
        db.ForeignKey("assessments.id", ondelete="CASCADE"),
        nullable=False,
    )
    name = db.Column(db.String(80), nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)

    assessment = db.relationship("Assessment", back_populates="symptoms")
