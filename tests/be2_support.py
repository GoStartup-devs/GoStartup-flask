"""Shared helpers for the BE-2 test scripts (tests/be2_*.py).

Every script runs against gostartup_dev only (tests/helpers.make_app) and
deletes the rows it creates. Test data is recognizable: project titles start
with "TEST BE2".

Set BE2_STUB_TEMPLATES=1 to render tiny stub templates instead of the real
pages (isolates the back end from template work in progress).
"""
import os
import re
import sys
import traceback
from datetime import date, timedelta
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from jinja2 import ChoiceLoader, DictLoader  # noqa: E402

from helpers import captured_templates, dev_sql, login_as, make_app  # noqa: E402,F401

TEST_PREFIX = "TEST BE2"
NONE = type(None)

# Templates rendered by BE-2 routes (stub mode only).
BE2_TEMPLATES = ["index.html", "dashboard.html", "dashboard_faculty.html",
                 "projects/list.html", "projects/detail.html", "projects/form.html",
                 "projects/manage.html", "applications/mine.html", "insights/index.html"]


def make_test_app():
    app = make_app()
    if os.environ.get("BE2_STUB_TEMPLATES") == "1":
        stubs = DictLoader({name: f"stub {name}" for name in BE2_TEMPLATES})
        app.jinja_loader = ChoiceLoader([stubs, app.jinja_loader])
    return app


# --------------------------------------------------------------------------
# Requests
# --------------------------------------------------------------------------

def render(app, client, url, method="get", data=None, expected_status=200):
    """Request a page and return (template_name, context) of the page rendered."""
    with captured_templates(app) as rendered:
        resp = getattr(client, method)(url, data=data)
    assert resp.status_code == expected_status, \
        f"{method.upper()} {url}: status {resp.status_code}, expected {expected_status}"
    assert rendered, f"{method.upper()} {url}: no template rendered"
    # The page template is the first one rendered (macros/includes come later).
    return rendered[0]


def location(resp):
    """Path (+ query/fragment) of a redirect response."""
    loc = resp.headers.get("Location", "")
    if loc.startswith("http://localhost"):
        loc = loc[len("http://localhost"):]
    return loc


def assert_redirect(resp, path_prefix):
    assert resp.status_code == 302, f"expected redirect, got {resp.status_code}"
    assert location(resp).startswith(path_prefix), \
        f"redirect to {location(resp)!r}, expected {path_prefix!r}"


def flashes(client):
    """Flashed (category, message) pairs waiting in the session (and clear them)."""
    with client.session_transaction() as sess:
        messages = sess.get("_flashes", [])
        sess.pop("_flashes", None)
    return [tuple(m) for m in messages]


def assert_flash(client, message, category):
    found = flashes(client)
    assert (category, message) in found, f"flash {category}/{message!r} not in {found}"


# --------------------------------------------------------------------------
# Context shape checks
# --------------------------------------------------------------------------

def check_dict(value, spec, where, exact=True):
    """``spec``: key -> type or tuple of types. With ``exact`` the dict must
    have exactly these keys."""
    assert isinstance(value, dict), f"{where}: expected dict, got {type(value).__name__}"
    missing = set(spec) - set(value)
    assert not missing, f"{where}: missing keys {sorted(missing)}"
    if exact:
        extra = set(value) - set(spec)
        assert not extra, f"{where}: unexpected keys {sorted(extra)}"
    for key, types in spec.items():
        if not isinstance(types, tuple):
            types = (types,)
        actual = value[key]
        ok = isinstance(actual, types)
        # bool is a subclass of int: an int field must not receive a bool
        if ok and isinstance(actual, bool) and bool not in types:
            ok = False
        assert ok, f"{where}: key {key!r} = {actual!r} ({type(actual).__name__}), expected {types}"


def check_list(values, spec, where, exact=True):
    assert isinstance(values, list), f"{where}: expected list, got {type(values).__name__}"
    for i, item in enumerate(values):
        check_dict(item, spec, f"{where}[{i}]", exact)


def check_context(context, keys, where):
    missing = [k for k in keys if k not in context]
    assert not missing, f"{where}: context keys missing {missing}"


PAGINATION_SPEC = {"page": int, "per_page": int, "total": int, "pages": int, "offset": int,
                   "has_prev": bool, "has_next": bool, "prev_page": (int, NONE),
                   "next_page": (int, NONE)}

CARD_SPEC = {"project_id": int, "title": str, "description": (str, NONE), "deadline": date,
             "status": str, "project_type": str, "creator_id": int, "creator_name": str,
             "subtype_label": str, "sponsor_name": (str, NONE), "sponsor_type": (str, NONE),
             "required_skills": list, "num_applications": int, "match_score": (int, NONE),
             "qualifies": (bool, NONE)}

SKILL_OPTION_SPEC = {"skill_id": int, "skill_name": str, "category": str,
                     "parent_skill_name": (str, NONE)}

APPLICATION_COUNTS_SPEC = {"total": int, "pending": int, "accepted": int, "rejected": int}

NUMBER = (int, float, Decimal)


# --------------------------------------------------------------------------
# Test data
# --------------------------------------------------------------------------

def today():
    return date.today()


def cleanup_test_data():
    """Delete every row created by the BE-2 tests. Projects cascade to their
    subtype rows, requirements, applications, teams, memberships and the
    notifications that reference them; the owner's 'system' notifications
    about applications (no project reference) are deleted explicitly."""
    dev_sql("DELETE FROM notification WHERE type = 'system' "
            "AND content LIKE %s", ('New application from % to "' + TEST_PREFIX + '%',))
    rows = dev_sql("DELETE FROM project WHERE title LIKE %s RETURNING project_id",
                   (TEST_PREFIX + "%",))
    return len(rows)


def trigger_exists(name):
    return bool(dev_sql("SELECT 1 FROM pg_trigger WHERE tgname = %s AND NOT tgisinternal",
                        (name,)))


def project_form(title, **overrides):
    """Valid POST data for projects.new (one mandatory requirement:
    SQL Databases >= 3). Keyword overrides replace / add fields."""
    data = {
        "title": title,
        "description": "Created by the BE-2 test scripts.",
        "deadline": (date.today() + timedelta(days=30)).isoformat(),
        "project_type": "student",
        "course_name": "CSC 3326",
        "company_name": "",
        "sponsor_id": "",
        "team_name": "",
        "req-0-skill_id": "3",
        "req-0-min_proficiency": "3",
        "req-0-is_mandatory": "1",
    }
    data.update(overrides)
    return data


def create_project(client, data):
    """POST /projects/new and return the new project id (asserts success)."""
    resp = client.post("/projects/new", data=data)
    assert resp.status_code == 302, f"project creation failed ({resp.status_code})"
    match = re.fullmatch(r"/projects/(\d+)", location(resp))
    assert match, f"unexpected redirect {location(resp)!r}"
    return int(match.group(1))


def students_with_skill(skill_id, min_level, exclude=(), limit=4, min_id=900):
    """Deterministic test applicants: students holding a skill at a level."""
    rows = dev_sql(
        "SELECT ss.student_id, s.first_name || ' ' || s.last_name AS name "
        "FROM student_skill AS ss JOIN student AS s ON s.student_id = ss.student_id "
        "WHERE ss.skill_id = %s AND ss.proficiency >= %s AND ss.student_id >= %s "
        "AND ss.student_id <> ALL(%s) ORDER BY ss.student_id LIMIT %s",
        (skill_id, min_level, min_id, list(exclude), limit))
    return [(r["student_id"], r["name"]) for r in rows]


def error_message_of(app, client, url, method="get", data=None, status=403):
    """Message passed to errors/error.html for an error response."""
    with captured_templates(app) as rendered:
        resp = getattr(client, method)(url, data=data)
    assert resp.status_code == status, f"{url}: {resp.status_code}, expected {status}"
    pages = [ctx for name, ctx in rendered if name == "errors/error.html"]
    assert pages, f"{url}: error page not rendered"
    return pages[0]["message"]


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------

def run_tests(title, tests, cleanup=None):
    """Run test functions in order, print PASS/FAIL, always run cleanup.
    Returns the number of failures."""
    print(f"== {title} ==")
    failures = 0
    try:
        for fn in tests:
            try:
                fn()
            except Exception:  # noqa: BLE001 - report and continue
                failures += 1
                print(f"FAIL {fn.__name__}")
                traceback.print_exc()
            else:
                print(f"PASS {fn.__name__}")
    finally:
        if cleanup is not None:
            removed = cleanup()
            print(f"cleanup: {removed} test project(s) deleted")
    print(f"{len(tests) - failures}/{len(tests)} passed\n")
    return failures
