"""Sign in, register and sign out."""
from __future__ import annotations

from flask import Blueprint, redirect, render_template, request, url_for

from app.services import accounts
from app.utils import validation
from app.utils.identity import current_user, login_user, logout_user, safe_next


bp = Blueprint("auth", __name__)


def _destination():
    return safe_next(request.values.get("next")) or url_for("pages.assess")


def _render(template, status=200, **context):
    return render_template(template, next=safe_next(request.values.get("next")) or "", **context), status


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(_destination())
    if request.method == "GET":
        return _render("pages/login.html", active_page="login", errors={}, values={})

    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    errors = {}
    if not email:
        errors["email"] = "Enter your email address."
    if not password:
        errors["password"] = "Enter your password."

    if not errors:
        user = accounts.authenticate(email, password)
        if user is not None:
            login_user(user)
            return redirect(_destination())
        # One message for both cases: do not reveal which emails are registered.
        errors["form"] = "Incorrect email or password."

    return _render("pages/login.html", status=400, active_page="login",
                   errors=errors, values={"email": email})


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user() is not None:
        return redirect(_destination())
    if request.method == "GET":
        return _render("pages/register.html", active_page="register", errors={}, values={})

    form = request.form
    values = {"name": (form.get("name") or "").strip(), "email": (form.get("email") or "").strip().lower()}
    cleaned, errors = validation.clean_registration(form)

    if not errors:
        try:
            user = accounts.register(**cleaned)
        except validation.ValidationError as error:
            errors[error.field or "form"] = error.message
        else:
            login_user(user)
            return redirect(_destination())

    return _render("pages/register.html", status=400, active_page="register",
                   errors=errors, values=values)


@bp.post("/logout")
def logout():
    logout_user()
    return redirect(url_for("pages.home"))
