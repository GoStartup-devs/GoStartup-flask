"""Sessions, access-control decorators and CSRF protection.

Session layout (set by auth.login / auth.register through login_user)::

    session["user"] = {"kind": "student" | "faculty",
                       "id": 168,                  # student_id or faculty_id
                       "name": "Leo Silva",        # faculty: faculty_name
                       "email": "leo.silva@aui.ma"}
    session["csrf_token"] = "<random string>"

``load_current_user`` (before_request) copies session["user"] into ``g.user``
(``None`` when signed out).

Prototype limitation: the schema has no password column, so signing in only
requires an existing AUI email address.
"""
import hmac
import secrets
from functools import wraps

from flask import abort, current_app, flash, g, redirect, request, session, url_for

CSRF_SESSION_KEY = "csrf_token"
CSRF_FORM_FIELD = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")


# --------------------------------------------------------------------------
# Current user
# --------------------------------------------------------------------------

# Requests that never need the signed-in account (files, the live-update stream)
_NO_ACCOUNT_CHECK = {"static", "pwa.service_worker", "pwa.offline", "api.events", "api.ping"}


def load_current_user():
    """before_request hook: expose the signed-in user as g.user (dict or None).

    The session lives in a browser cookie, so it can outlive the account it names:
    the database was re-created (setup, --reset-database), the student or faculty
    row was deleted, or the app now uses another database (gostartup vs
    gostartup_dev). Such a session is signed out with a message instead of
    breaking the pages (the dashboard used to answer 404). Only the "user" entry
    is removed, so the CSRF token of a pending form stays valid.
    """
    user = session.get("user")
    g.user = user
    if not user or request.endpoint in _NO_ACCOUNT_CHECK or request.endpoint is None:
        return
    import psycopg
    from app.db import query_one
    # Fixed table/column names (never user input); the id is a bound parameter.
    if user.get("kind") == "faculty":
        sql = "SELECT 1 AS found FROM faculty WHERE faculty_id = %s"
    else:
        sql = "SELECT 1 AS found FROM student WHERE student_id = %s"
    try:
        found = query_one(sql, (user.get("id"),))
    except psycopg.Error:
        return   # database unreachable: the page itself reports the problem
    if found is None:
        session.pop("user", None)
        g.user = None
        g.stale_sign_out = True
        flash("You were signed out because %s is no longer in this database (it may have "
              "been reset or changed). Please sign in again." % (user.get("name") or "your account"),
              "warning")


def login_user(kind, user_id, name, email):
    """Start a fresh session for the given account (clears the old session,
    which also rotates the CSRF token). Call flash() AFTER this."""
    session.clear()
    session["user"] = {"kind": kind, "id": int(user_id), "name": name, "email": email}
    g.user = session["user"]


def logout_user():
    session.clear()
    g.user = None


def is_student():
    return bool(g.get("user")) and g.user["kind"] == "student"


def is_faculty():
    return bool(g.get("user")) and g.user["kind"] == "faculty"


def current_student_id():
    """student_id of the signed-in student, or None."""
    return g.user["id"] if is_student() else None


def current_faculty_id():
    """faculty_id of the signed-in faculty member, or None."""
    return g.user["id"] if is_faculty() else None


# --------------------------------------------------------------------------
# Decorators
# --------------------------------------------------------------------------

def _redirect_to_login():
    if not g.get("stale_sign_out"):   # that message already says to sign in again
        flash("Please sign in to continue.", "warning")
    return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))


def login_required(view):
    """Any signed-in user (student or faculty)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return _redirect_to_login()
        return view(*args, **kwargs)
    return wrapped


def student_required(view):
    """Signed-in student only; faculty get 403."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return _redirect_to_login()
        if g.user["kind"] != "student":
            abort(403, description="This page is only available to students.")
        return view(*args, **kwargs)
    return wrapped


def faculty_required(view):
    """Signed-in faculty member only; students get 403."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return _redirect_to_login()
        if g.user["kind"] != "faculty":
            abort(403, description="This action is only available to faculty members.")
        return view(*args, **kwargs)
    return wrapped


# --------------------------------------------------------------------------
# CSRF
# --------------------------------------------------------------------------

def csrf_token():
    """Return the session's CSRF token, creating it if needed.
    Registered as the Jinja global ``csrf_token()``."""
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def validate_csrf():
    """before_request hook: every non-GET request must carry the token, either
    as the form field ``csrf_token`` or the ``X-CSRF-Token`` header.
    GET endpoints (including the JSON API) are exempt."""
    if request.method in SAFE_METHODS:
        return
    if not current_app.config.get("CSRF_ENABLED", True):
        return
    sent = request.form.get(CSRF_FORM_FIELD) or request.headers.get(CSRF_HEADER)
    expected = session.get(CSRF_SESSION_KEY)
    if not sent or not expected or not hmac.compare_digest(str(sent), str(expected)):
        abort(400, description="Your session expired or the form's security token is "
                               "invalid. Please reload the page and try again.")
