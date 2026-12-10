"""Shared fixtures: a fresh app on an in-memory database for every test."""
import pytest

import config
from app import create_app
from app.extensions import db


PASSWORD = "correct-horse-7"


def make_user(email="ada@example.com", name="Ada Lovelace"):
    from app.services import accounts

    return accounts.register(name, email, PASSWORD)


def sign_in(client, user):
    with client.session_transaction() as session:
        session["user_id"] = user.id
    return client


@pytest.fixture(autouse=True)
def app():
    application = create_app(config.TestConfig)

    # Tests hold one app context open so they can touch the database directly.
    # In production every request gets its own context, and so its own `g`;
    # emptying `g` before each request reproduces that here, so per-request
    # caches (the current user, the CSRF token) cannot leak between requests.
    @application.before_request
    def _fresh_request_globals():
        from flask import g

        for key in list(g):
            g.pop(key)

    application.before_request_funcs[None].insert(0, application.before_request_funcs[None].pop())

    with application.app_context():
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def user(app):
    return make_user()


@pytest.fixture
def anon(app):
    """A browser that has not signed in."""
    return app.test_client()


@pytest.fixture
def client(app, user):
    """A browser signed in as `user` - what most tests need."""
    return sign_in(app.test_client(), user)


@pytest.fixture
def csrf_headers(client):
    """A CSRF token bound to this client's session, as the page's meta tag would carry."""
    from flask import session as request_session
    from flask_wtf.csrf import generate_csrf

    with client.session_transaction() as session:
        with client.application.test_request_context():
            token = generate_csrf()
            session.update(request_session)
    return {"X-CSRFToken": token}
