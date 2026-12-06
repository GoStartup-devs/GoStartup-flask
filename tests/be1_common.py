"""Small test toolkit shared by the BE-1 test scripts (tests/be1_*.py).

Every script creates a Checker, calls check(...) for each assertion and ends
with ``sys.exit(checker.summary())``. Test rows use recognizable values
(emails test.be1.<n>@aui.ma, titles starting with "TEST BE1") and are deleted
by cleanup_test_rows().
"""
import datetime
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(__file__))

from helpers import captured_templates, dev_sql, login_as, make_app  # noqa: E402,F401

TEST_EMAIL_LIKE = "test.be1.%@aui.ma"
TEST_TITLE_LIKE = "TEST BE1%"


class Checker:
    def __init__(self, name):
        self.name = name
        self.passed = 0
        self.failed = []

    def check(self, condition, label, detail=None):
        if condition:
            self.passed += 1
        else:
            message = label if detail is None else f"{label} -> {detail!r}"
            self.failed.append(message)
            print(f"  FAIL {message}")
        return bool(condition)

    def section(self, title):
        print(f"- {title}")

    def run(self, func):
        """Run one test function; an exception counts as a failure."""
        try:
            func()
        except Exception:  # noqa: BLE001 - report and continue with the next test
            self.failed.append(f"{func.__name__} raised an exception")
            print(f"  FAIL {func.__name__} raised:")
            traceback.print_exc()

    def summary(self):
        total = self.passed + len(self.failed)
        status = "OK" if not self.failed else "FAILED"
        print(f"{self.name}: {status} {self.passed}/{total} checks passed")
        return 0 if not self.failed else 1


# --------------------------------------------------------------------------
# Flask test client helpers
# --------------------------------------------------------------------------

def get_page(app, client, url):
    """GET url; returns (response, template_name, context) of the first
    rendered template (None, None when nothing was rendered)."""
    with captured_templates(app) as rendered:
        resp = client.get(url)
    if rendered:
        return resp, rendered[0][0], rendered[0][1]
    return resp, None, None


def post_page(app, client, url, data=None):
    """POST url (no redirect following); returns (response, template, context)."""
    with captured_templates(app) as rendered:
        resp = client.post(url, data=data or {})
    if rendered:
        return resp, rendered[0][0], rendered[0][1]
    return resp, None, None


def pop_flashes(client):
    """Flashed messages waiting in the session, as [(category, message)];
    removes them so the next check starts clean."""
    with client.session_transaction() as sess:
        flashes = list(sess.get("_flashes", []))
        sess.pop("_flashes", None)
    return [tuple(f) for f in flashes]


def session_user(client):
    with client.session_transaction() as sess:
        return sess.get("user")


def location(resp):
    """Redirect target without scheme/host (Werkzeug may return a relative URL)."""
    loc = resp.headers.get("Location", "")
    if loc.startswith("http://localhost"):
        loc = loc[len("http://localhost"):]
    return loc


def check_keys(ck, context, spec, where):
    """spec: {key: type or tuple of types}; every key must exist with that type
    (use type(None) to allow None)."""
    for key, types in spec.items():
        if not ck.check(context is not None and key in context, f"{where}: key '{key}' present"):
            continue
        ck.check(isinstance(context[key], types), f"{where}: key '{key}' type",
                 type(context[key]).__name__)


def check_row_keys(ck, row, spec, where):
    """Same as check_keys for one row dict (e.g. the first skill)."""
    check_keys(ck, row, spec, where)


DATE = datetime.date
INT = int
OPT_INT = (int, type(None))
OPT_STR = (str, type(None))
BOOL = bool


# --------------------------------------------------------------------------
# Test data
# --------------------------------------------------------------------------

def cleanup_test_rows():
    """Delete every row created by the BE-1 tests (cascades remove skills,
    interests, endorsements, notifications, requirements, teams, members ...)."""
    projects = dev_sql("SELECT project_id FROM project WHERE title LIKE %s", (TEST_TITLE_LIKE,))
    for p in projects:
        dev_sql("DELETE FROM notification WHERE type = 'system' AND content LIKE %s",
                ('%"' + TEST_TITLE_LIKE + '".',))
        dev_sql("DELETE FROM project WHERE project_id = %s", (p["project_id"],))
    dev_sql("DELETE FROM student WHERE email LIKE %s", (TEST_EMAIL_LIKE,))


def create_test_student(n=1, first="Testa", last="Beone"):
    """Insert a student directly (autocommit) and return its id."""
    email = f"test.be1.{n}@aui.ma"
    dev_sql("DELETE FROM student WHERE email = %s", (email,))
    row = dev_sql("INSERT INTO student (student_id, first_name, last_name, email, birth_date) "
                  "SELECT COALESCE(MAX(student_id), 0) + 1, %s, %s, %s, DATE '2004-03-15' "
                  "FROM student RETURNING student_id", (first, last, email))
    return row[0]["student_id"]
