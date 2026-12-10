"""MedExplain-RAG application factory.

An evidence-grounded, multimodal, explainable preliminary health assessment app.
"""
from __future__ import annotations

import logging

from flask import Flask
from sqlalchemy import event
from sqlalchemy.engine import Engine

import config
from app import routes
from app.extensions import csrf, db
from app.utils.identity import current_user


CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data: blob:",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
])


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(connection, _record):
    """SQLite ignores foreign keys (and so ON DELETE CASCADE) unless told otherwise."""
    if connection.__class__.__module__.startswith("sqlite3"):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(config_object=config.Config):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    config.INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    app = Flask(__name__, instance_path=str(config.INSTANCE_DIR))
    app.config.from_object(config_object)

    db.init_app(app)
    csrf.init_app(app)
    routes.register(app)

    with app.app_context():
        from app import models  # noqa: F401 - registers the tables

        db.create_all()

    @app.context_processor
    def inject_globals():
        return {"disclaimer": config.DISCLAIMER, "current_user": current_user(), "limits": {
            "message": config.MAX_MESSAGE_CHARS,
            "note": config.MAX_NOTE_CHARS,
            "images": config.MAX_IMAGES,
            "upload_mb": config.MAX_UPLOAD_MB,
            "password_min": config.MIN_PASSWORD_CHARS,
        }}

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    return app
