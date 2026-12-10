"""Assessment history - create, read, update, delete and summarise.

Every function is scoped by session id, so one browser can never read or
change another's records. Writes that fail are rolled back and logged rather
than raised: losing a history row is not worth failing an assessment.
"""
from __future__ import annotations

import logging
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError

import config
from app.extensions import db
from app.models import Assessment, AssessmentSymptom, VisitorSession


logger = logging.getLogger(__name__)

TIMELINE_DAYS = 14


def new_session_id():
    return uuid.uuid4().hex


def ensure_session(session_id):
    """Create the visitor row on first use and stamp it on every later one."""
    visitor = db.session.get(VisitorSession, session_id)
    if visitor is None:
        visitor = VisitorSession(id=session_id)
        db.session.add(visitor)
    else:
        visitor.last_seen_at = datetime.now(timezone.utc)
    return visitor


def _scoped(session_id):
    return Assessment.query.filter(Assessment.session_id == session_id)


def save(session_id, message, result, has_images=False, source="chat"):
    """Persist one assessment and return its id, or None if it could not be saved."""
    try:
        candidates = (result.get("explanation") or {}).get("candidates") or []
        top = candidates[0] if candidates else {}
        level = (result.get("triage") or {}).get("level", "routine")

        ensure_session(session_id)
        record = Assessment(
            id=uuid.uuid4().hex,
            session_id=session_id,
            message=message[:config.MAX_MESSAGE_CHARS],
            source=source if source in {"chat", "checker"} else "chat",
            triage_level=level if level in config.TRIAGE_LEVELS else "routine",
            top_condition=top.get("condition"),
            top_score=top.get("score"),
            has_images=bool(has_images),
            elapsed_ms=(result.get("meta") or {}).get("elapsed_ms"),
            payload=result,
        )
        seen = set()
        for position, name in enumerate(result.get("symptoms") or []):
            name = str(name).strip().lower()[:80]
            if name and name not in seen:
                seen.add(name)
                record.symptoms.append(AssessmentSymptom(name=name, position=position))

        db.session.add(record)
        db.session.commit()
        return record.id
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.warning("Could not save assessment history: %s", exc)
        return None


def list_for(session_id, limit=100, triage_level=None, query=None):
    statement = _scoped(session_id)
    if triage_level:
        statement = statement.filter(Assessment.triage_level == triage_level)
    if query:
        like = f"%{query}%"
        statement = statement.filter(or_(
            Assessment.message.ilike(like),
            Assessment.top_condition.ilike(like),
            Assessment.note.ilike(like),
            Assessment.symptoms.any(AssessmentSymptom.name.ilike(like)),
        ))
    rows = (statement.order_by(Assessment.created_at.desc())
            .limit(max(1, min(int(limit), 500))).all())
    return [row.to_summary() for row in rows]


def _find(session_id, record_id):
    return _scoped(session_id).filter(Assessment.id == record_id).first()


def get(session_id, record_id):
    record = _find(session_id, record_id)
    return record.to_detail() if record else None


def update_note(session_id, record_id, note):
    """Attach the user's own note to an assessment. Returns the summary or None."""
    record = _find(session_id, record_id)
    if record is None:
        return None
    try:
        record.note = note[:config.MAX_NOTE_CHARS]
        db.session.commit()
        return record.to_summary()
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.warning("Could not update assessment %s: %s", record_id, exc)
        raise


def delete(session_id, record_id):
    record = _find(session_id, record_id)
    if record is None:
        return False
    try:
        db.session.delete(record)
        db.session.commit()
        return True
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.warning("Could not delete assessment %s: %s", record_id, exc)
        raise


def clear(session_id):
    try:
        records = _scoped(session_id).all()
        for record in records:
            db.session.delete(record)
        db.session.commit()
        return len(records)
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.warning("Could not clear history: %s", exc)
        raise


def stats(session_id):
    """Aggregates behind the History insights strip."""
    total = _scoped(session_id).count()

    by_level = dict(
        db.session.query(Assessment.triage_level, func.count(Assessment.id))
        .filter(Assessment.session_id == session_id)
        .group_by(Assessment.triage_level).all()
    )
    common_conditions = (
        db.session.query(Assessment.top_condition, func.count(Assessment.id).label("n"))
        .filter(Assessment.session_id == session_id, Assessment.top_condition.isnot(None))
        .group_by(Assessment.top_condition).order_by(func.count(Assessment.id).desc())
        .limit(5).all()
    )
    common_symptoms = (
        db.session.query(AssessmentSymptom.name, func.count(AssessmentSymptom.id).label("n"))
        .join(Assessment).filter(Assessment.session_id == session_id)
        .group_by(AssessmentSymptom.name).order_by(func.count(AssessmentSymptom.id).desc())
        .limit(6).all()
    )

    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=TIMELINE_DAYS - 1)
    recent = (
        db.session.query(Assessment.created_at)
        .filter(Assessment.session_id == session_id,
                Assessment.created_at >= datetime.combine(start, datetime.min.time()))
        .all()
    )
    per_day = Counter(row.created_at.date() for row in recent)
    timeline = [
        {"date": (start + timedelta(days=offset)).isoformat(),
         "n": per_day.get(start + timedelta(days=offset), 0)}
        for offset in range(TIMELINE_DAYS)
    ]

    return {
        "total": total,
        "by_level": {level: by_level.get(level, 0) for level in config.TRIAGE_LEVELS},
        "common_conditions": [{"top_condition": name, "n": n} for name, n in common_conditions],
        "common_symptoms": [{"symptom": name, "n": n} for name, n in common_symptoms],
        "timeline": timeline,
    }
