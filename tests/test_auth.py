"""Accounts: registration, sign-in, sign-out, and what is gated behind them."""
from __future__ import annotations

import re

import pytest

from app.models import User
from tests.conftest import PASSWORD, make_user, sign_in


def csrf_from(response):
    return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()


def submit(client, path, **fields):
    """Load the form for its CSRF token, then post it - as a browser would."""
    token = csrf_from(client.get(path))
    return client.post(path, data={"csrf_token": token, **fields})


def register(client, **overrides):
    fields = {"name": "Grace Hopper", "email": "grace@example.com",
              "password": PASSWORD, "confirm": PASSWORD, **overrides}
    return submit(client, "/register", **fields)


# --- Pages ------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/login", "/register"])
def test_auth_pages_render(anon, path):
    response = anon.get(path)
    assert response.status_code == 200
    assert b'name="csrf_token"' in response.data


# --- Registration -------------------------------------------------------------
def test_register_creates_a_hashed_account_and_signs_in(anon):
    response = register(anon)
    assert response.status_code == 302 and response.headers["Location"].endswith("/assess")

    user = User.query.filter_by(email="grace@example.com").one()
    assert user.password_hash != PASSWORD and user.check_password(PASSWORD)
    assert anon.get("/assess").status_code == 200, "registering should sign the user in"


@pytest.mark.parametrize("overrides, field_error", [
    ({"name": ""}, b"Enter your name."),
    ({"email": "not-an-email"}, b"Enter a valid email address"),
    ({"password": "short1", "confirm": "short1"}, b"Use at least 8 characters."),
    ({"password": "onlyletters", "confirm": "onlyletters"}, b"Mix letters with at least one number or symbol."),
    ({"confirm": "something-else-9"}, b"The two passwords do not match."),
])
def test_register_rejects_invalid_input(anon, overrides, field_error):
    response = register(anon, **overrides)
    assert response.status_code == 400
    assert field_error in response.data
    assert User.query.count() == 0


def test_register_rejects_a_duplicate_email(anon, user):
    response = register(anon, email=user.email.upper())
    assert response.status_code == 400
    assert b"already exists" in response.data
    assert User.query.count() == 1


def test_register_keeps_what_was_typed_but_never_the_password(anon):
    response = register(anon, confirm="mismatch-1")
    assert b'value="grace@example.com"' in response.data
    assert PASSWORD.encode() not in response.data


# --- Sign in / out --------------------------------------------------------------
def test_login_and_logout(anon, user):
    response = submit(anon, "/login", email=user.email, password=PASSWORD)
    assert response.status_code == 302
    assert anon.get("/history").status_code == 200

    token = csrf_from(anon.get("/"))  # the sign-out form in the top bar
    assert anon.post("/logout", data={"csrf_token": token}).status_code == 302
    assert anon.get("/history").status_code == 302


@pytest.mark.parametrize("email, password", [
    ("ada@example.com", "wrong-password-1"),
    ("nobody@example.com", PASSWORD),
])
def test_login_failure_does_not_say_which_part_was_wrong(anon, user, email, password):
    response = submit(anon, "/login", email=email, password=password)
    assert response.status_code == 400
    assert b"Incorrect email or password." in response.data
    assert anon.get("/assess").status_code == 302


def test_login_requires_a_csrf_token(anon, user):
    assert anon.post("/login", data={"email": user.email, "password": PASSWORD}).status_code == 400


def test_logout_cannot_be_triggered_by_a_link(client):
    assert client.get("/logout").status_code == 405


def test_login_returns_to_the_page_you_wanted(anon, user):
    assert anon.get("/history").headers["Location"].endswith("/login?next=/history")

    token = csrf_from(anon.get("/login?next=/history"))
    response = anon.post("/login", data={"csrf_token": token, "next": "/history",
                                         "email": user.email, "password": PASSWORD})
    assert response.headers["Location"].endswith("/history")


@pytest.mark.parametrize("target", ["https://evil.example/", "//evil.example/", "javascript:alert(1)"])
def test_login_ignores_off_site_redirects(anon, user, target):
    token = csrf_from(anon.get("/login"))
    response = anon.post("/login", data={"csrf_token": token, "next": target,
                                         "email": user.email, "password": PASSWORD})
    assert response.headers["Location"].endswith("/assess")


def test_signed_in_users_skip_the_auth_pages(client):
    assert client.get("/login").status_code == 302
    assert client.get("/register").status_code == 302


# --- Gating -------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/assess", "/checker", "/history"])
def test_personal_pages_redirect_to_login(anon, path):
    response = anon.get(path)
    assert response.status_code == 302 and "/login" in response.headers["Location"]


@pytest.mark.parametrize("path", ["/", "/medicines", "/conditions", "/knowledge", "/about"])
def test_reference_pages_stay_public(anon, path):
    assert anon.get(path).status_code == 200


def test_api_requires_sign_in(anon):
    response = anon.get("/api/history")
    assert response.status_code == 401
    assert response.get_json()["code"] == "auth"


def test_history_follows_the_account_across_browsers(app, client, csrf_headers, user):
    record_id = client.post("/api/chat", json={"message": "fever and cough"},
                            headers=csrf_headers).get_json()["record_id"]
    other_browser = sign_in(app.test_client(), user)
    assert [item["id"] for item in other_browser.get("/api/history").get_json()["items"]] == [record_id]


def test_one_user_cannot_read_or_change_anothers_history(app, client, csrf_headers):
    record_id = client.post("/api/chat", json={"message": "fever and cough"},
                            headers=csrf_headers).get_json()["record_id"]

    stranger = sign_in(app.test_client(), make_user("eve@example.com", "Eve"))
    assert stranger.get("/api/history").get_json()["items"] == []
    assert stranger.get(f"/api/history/{record_id}").status_code == 404
    assert stranger.get(f"/history/{record_id}/report").status_code == 404

    assert client.get(f"/api/history/{record_id}").status_code == 200
