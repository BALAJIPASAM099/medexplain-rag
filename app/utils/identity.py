"""Who is making this request.

The signed, HttpOnly session cookie carries only the user's id. Page
JavaScript never sees it and a client cannot claim another account's history.
"""
from __future__ import annotations

from functools import wraps
from urllib.parse import urlsplit

from flask import g, jsonify, redirect, request, session, url_for

from app.extensions import db
from app.models import User


USER_KEY = "user_id"


def current_user():
    """The signed-in user, or None. Looked up once per request."""
    if "current_user" not in g:
        user_id = session.get(USER_KEY)
        g.current_user = db.session.get(User, user_id) if user_id else None
    return g.current_user


def login_user(user):
    # Start from an empty session so a pre-login session id cannot be reused.
    session.clear()
    session[USER_KEY] = user.id
    session.permanent = True
    g.current_user = user


def logout_user():
    session.clear()
    g.pop("current_user", None)


def current_session_id():
    """The history bucket of the signed-in user. Only call behind login_required."""
    return current_user().visitor_session_id


def safe_next(target):
    """Only follow post-login redirects that stay on this site."""
    if not target:
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is not None:
            return view(*args, **kwargs)
        if request.path.startswith("/api/"):
            return jsonify({"error": "Please sign in to continue.", "code": "auth"}), 401
        return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
    return wrapped
