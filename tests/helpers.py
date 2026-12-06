"""Test helpers shared by all agents (owner: Supervisor).

Usage from a script in tests/ (run from the repository root)::

    from helpers import make_app, login_as, captured_templates, dev_sql

    app = make_app()
    client = app.test_client()
    login_as(client, "student", 168)                 # Leo Silva
    with captured_templates(app) as rendered:
        resp = client.get("/profile")
    name, context = rendered[0]
    assert name == "students/profile.html"
    assert "skills" in context

Every helper works on the development database gostartup_dev ONLY.
"""
import os
import sys
from contextlib import contextmanager

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import psycopg  # noqa: E402
from flask import template_rendered  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app import create_app  # noqa: E402
from app.db import conninfo  # noqa: E402

DEV_DB = "gostartup_dev"


def make_app(**overrides):
    """App bound to gostartup_dev, TESTING on (exceptions propagate), CSRF off."""
    config = {"DB_NAME": DEV_DB, "TESTING": True, "CSRF_ENABLED": False}
    config.update(overrides)
    if config["DB_NAME"] != DEV_DB:
        raise RuntimeError("Tests must only use the gostartup_dev database.")
    return create_app(config)


def login_as(client, kind="student", user_id=168, name=None, email=None):
    """Put a user in the test client's session without going through /login.
    name/email are looked up in the database when omitted."""
    if name is None or email is None:
        if kind == "student":
            row = dev_sql("SELECT first_name || ' ' || last_name AS name, email "
                          "FROM student WHERE student_id = %s", (user_id,))
        else:
            row = dev_sql("SELECT faculty_name AS name, email FROM faculty "
                          "WHERE faculty_id = %s", (user_id,))
        if not row:
            raise ValueError(f"No {kind} with id {user_id} in {DEV_DB}")
        name = name or row[0]["name"]
        email = email or row[0]["email"]
    with client.session_transaction() as sess:
        sess["user"] = {"kind": kind, "id": int(user_id), "name": name, "email": email}
        sess["csrf_token"] = "test-csrf-token"


@contextmanager
def captured_templates(app):
    """Collect (template_name, context) for every template rendered inside
    the block (uses Flask's template_rendered signal)."""
    recorded = []

    def record(sender, template, context, **extra):
        recorded.append((template.name, context))

    template_rendered.connect(record, app)
    try:
        yield recorded
    finally:
        template_rendered.disconnect(record, app)


def dev_sql(query, params=None):
    """Run one statement on gostartup_dev in autocommit mode (for setup,
    assertions and cleanup in test scripts). Returns a list of dict rows
    (empty list for statements without a result)."""
    app = make_app()
    info = conninfo(app.config)
    with psycopg.connect(info, row_factory=dict_row, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchall() if cur.description else []
