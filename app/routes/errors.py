"""Error handling: JSON for the API, a designed page for everything else."""
from __future__ import annotations

import logging

from flask import jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

import config
from app.extensions import db
from app.utils.validation import ValidationError


logger = logging.getLogger(__name__)

PAGE_COPY = {
    400: ("That request didn't make sense", "Something about it was malformed. Go back and try again."),
    401: ("Please sign in", "You need to be signed in to see that."),
    403: ("Not allowed", "You don't have access to that."),
    404: ("We couldn't find that page", "The link may be old, or the record may have been deleted."),
    405: ("That action isn't supported here", "The page exists, but not for that kind of request."),
    413: ("That upload is too large", f"Uploads are limited to {config.MAX_UPLOAD_MB} MB per request."),
    500: ("Something went wrong on our side", "It has been logged. Please go back and try again."),
}


def _wants_json():
    return request.path.startswith("/api/")


def _respond(status, message=None, **extra):
    title, detail = PAGE_COPY.get(status, PAGE_COPY[500])
    if _wants_json():
        return jsonify({"error": message or detail, **extra}), status
    return render_template("pages/error.html", status=status, title=title,
                           detail=message or detail), status


def register(app):
    @app.errorhandler(ValidationError)
    def invalid(error):
        return _respond(400, error.message, field=error.field)

    @app.errorhandler(CSRFError)
    def csrf_failed(_error):
        return _respond(400, "Your session expired. Reload the page and try again.", code="csrf")

    @app.errorhandler(413)
    def too_large(_error):
        return _respond(413, f"Upload exceeds the {config.MAX_UPLOAD_MB} MB limit.")

    @app.errorhandler(SQLAlchemyError)
    def database_failed(error):
        db.session.rollback()
        logger.exception("Database error: %s", error)
        return _respond(500, "The database could not complete that. Please try again.")

    @app.errorhandler(HTTPException)
    def http_error(error):
        return _respond(error.code or 500, PAGE_COPY.get(error.code, (None, error.description))[1])

    @app.errorhandler(Exception)
    def unhandled(error):
        logger.exception("Unhandled error: %s", error)
        return _respond(500)
