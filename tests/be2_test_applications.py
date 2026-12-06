"""BE-2 applications: applications.apply (every refusal rule, the database
guard as safety net), applications.mine and applications.withdraw.

Creates one project titled "TEST BE2 ..." owned by student 1001 and deletes
it (with its applications, memberships and notifications) at the end.

Run from the repository root:
    .venv/Scripts/python.exe tests/be2_test_applications.py
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from be2_support import (TEST_PREFIX, assert_flash, assert_redirect,  # noqa: E402
                         cleanup_test_data, create_project, dev_sql, flashes, location, login_as, make_test_app,
                         project_form, render, run_tests, students_with_skill,
                         trigger_exists)

import app.routes.applications as applications_module  # noqa: E402  (path set by helpers)

app = make_test_app()

OWNER = 1001          # Lakshmi Cook, owner of the test project
FACULTY = 1
TITLE = TEST_PREFIX + " Application Flow"
STATE = {}


def client(kind=None, user_id=None):
    c = app.test_client()
    if kind:
        login_as(c, kind, user_id)
    return c


def application_row(sid, pid):
    rows = dev_sql("SELECT status, applied_on FROM application "
                   "WHERE student_id = %s AND project_id = %s", (sid, pid))
    return rows[0] if rows else None


def test_setup_project():
    pid = create_project(client("student", OWNER), project_form(TITLE))
    STATE["pid"] = pid
    STATE["students"] = students_with_skill(3, 3, exclude=[OWNER], limit=4, min_id=1050)
    assert len(STATE["students"]) == 4


def test_apply_success():
    pid = STATE["pid"]
    sid, name = STATE["students"][0]
    c = client("student", sid)
    resp = c.post(f"/projects/{pid}/apply")
    assert_redirect(resp, f"/projects/{pid}")
    assert_flash(c, "Application sent! The project owner has been notified.", "success")
    assert application_row(sid, pid) == {"status": "pending", "applied_on": date.today()}
    if trigger_exists("trg_application_created"):
        assert dev_sql("SELECT 1 FROM notification WHERE student_id = %s "
                       "AND type = 'application' AND related_project_id = %s", (sid, pid))
        content = f'New application from {name} to "{TITLE}".'
        assert dev_sql("SELECT 1 FROM notification WHERE student_id = %s AND type = 'system' "
                       "AND content = %s", (OWNER, content))
    # the detail page now shows the application
    _, ctx = render(app, c, f"/projects/{pid}")
    assert ctx["my_application"] == {"status": "pending", "applied_on": date.today()}
    assert ctx["apply_block_reason"] == "You already applied to this project."


def test_apply_refusals():
    pid = STATE["pid"]
    sid = STATE["students"][0][0]
    c = client("student", sid)
    c.post(f"/projects/{pid}/apply")
    assert_flash(c, "You already applied to this project.", "warning")
    assert dev_sql("SELECT COUNT(*) AS n FROM application WHERE project_id = %s",
                   (pid,))[0]["n"] == 1

    own = client("student", OWNER)
    resp = own.post(f"/projects/{pid}/apply")
    assert_redirect(resp, f"/projects/{pid}")
    assert_flash(own, "You cannot apply to your own project.", "warning")
    assert application_row(OWNER, pid) is None

    # an existing member of project 3 (not its creator)
    member = dev_sql("SELECT m.student_id FROM membership m JOIN project p ON p.project_id = "
                     "m.project_id WHERE m.project_id = 3 AND m.student_id <> p.creator_id "
                     "ORDER BY m.student_id LIMIT 1")[0]["student_id"]
    mc = client("student", member)
    mc.post("/projects/3/apply")
    assert_flash(mc, "You are already a member of this project.", "warning")

    # an open project whose deadline has passed (sample data)
    late = dev_sql("SELECT p.project_id FROM project p WHERE p.status = 'open' "
                   "AND p.deadline < CURRENT_DATE AND p.creator_id <> %(s)s "
                   "AND NOT EXISTS (SELECT 1 FROM membership m WHERE m.project_id = "
                   "p.project_id AND m.student_id = %(s)s) AND NOT EXISTS (SELECT 1 FROM "
                   "application a WHERE a.project_id = p.project_id AND a.student_id = %(s)s) "
                   "ORDER BY p.project_id LIMIT 1", {"s": sid})
    if late:
        lid = late[0]["project_id"]
        c.post(f"/projects/{lid}/apply")
        assert_flash(c, "The application deadline has passed.", "warning")
        assert application_row(sid, lid) is None

    # unknown project, faculty, visitor
    assert c.post("/projects/999999/apply").status_code == 404
    assert client("faculty", FACULTY).post(f"/projects/{pid}/apply").status_code == 403
    assert_redirect(client().post(f"/projects/{pid}/apply"), "/login")


def test_apply_not_open():
    pid = STATE["pid"]
    sid = STATE["students"][1][0]
    dev_sql("UPDATE project SET status = 'in_progress' WHERE project_id = %s", (pid,))
    try:
        c = client("student", sid)
        c.post(f"/projects/{pid}/apply")
        assert_flash(c, "This project is not open for applications.", "warning")
        assert application_row(sid, pid) is None
    finally:
        dev_sql("UPDATE project SET status = 'open' WHERE project_id = %s", (pid,))


def test_apply_database_guard():
    """If the Python checks were bypassed, trg_application_guard refuses the
    INSERT and its message is flashed (danger)."""
    if not trigger_exists("trg_application_guard"):
        print("  (skipped: trg_application_guard not installed)")
        return
    pid = STATE["pid"]
    sid = STATE["students"][1][0]
    real_query_one = applications_module.query_one

    def pretend_everything_is_fine(sql, params=None):
        row = real_query_one(sql, params)
        if row is not None:
            row.update({"creator_id": -1, "status": "open", "deadline_passed": False,
                        "is_member": False, "has_applied": False})
        return row

    dev_sql("UPDATE project SET status = 'completed' WHERE project_id = %s", (pid,))
    applications_module.query_one = pretend_everything_is_fine
    try:
        c = client("student", sid)
        resp = c.post(f"/projects/{pid}/apply")
        assert_redirect(resp, f"/projects/{pid}")
        assert_flash(c, "This project is not open for applications.", "danger")
        assert application_row(sid, pid) is None
    finally:
        applications_module.query_one = real_query_one
        dev_sql("UPDATE project SET status = 'open' WHERE project_id = %s", (pid,))


def test_member_cannot_apply_again():
    pid = STATE["pid"]
    sid = STATE["students"][0][0]
    owner = client("student", OWNER)
    owner.post(f"/projects/{pid}/applications/{sid}/accept", data={"team_no": "1"})
    assert application_row(sid, pid)["status"] == "accepted"
    c = client("student", sid)
    c.post(f"/projects/{pid}/apply")
    assert_flash(c, "You are already a member of this project.", "warning")


def test_mine_shows_test_project():
    pid = STATE["pid"]
    sid = STATE["students"][0][0]
    _, ctx = render(app, client("student", sid), "/applications")
    row = [a for a in ctx["applications"] if a["project_id"] == pid][0]
    assert row["status"] == "accepted" and row["title"] == TITLE
    assert row["team_no"] == 1 and row["role"] == "Member"
    assert row["team_name"] == (TITLE + " Core Team")[:50]
    assert row["subtype_label"] == "CSC 3326" and row["creator_id"] == OWNER
    assert row["project_status"] == "open" and row["applied_on"] == date.today()
    assert row["match_score"] == 100
    _, ctx = render(app, client("student", sid), "/applications?status=pending")
    assert all(a["project_id"] != pid for a in ctx["applications"])


def test_withdraw():
    pid = STATE["pid"]
    sid = STATE["students"][2][0]
    c = client("student", sid)
    c.post(f"/projects/{pid}/apply")
    assert_flash(c, "Application sent! The project owner has been notified.", "success")
    resp = c.post(f"/applications/{pid}/withdraw")
    assert_redirect(resp, "/applications")
    assert_flash(c, "Your application was withdrawn.", "info")
    assert application_row(sid, pid) is None
    if trigger_exists("trg_application_withdrawn"):
        assert not dev_sql("SELECT 1 FROM notification WHERE student_id = %s "
                           "AND type = 'application' AND related_project_id = %s", (sid, pid))
    # nothing left to withdraw
    c.post(f"/applications/{pid}/withdraw")
    assert_flash(c, "Only pending applications can be withdrawn.", "warning")
    # an accepted application cannot be withdrawn
    accepted = STATE["students"][0][0]
    ac = client("student", accepted)
    ac.post(f"/applications/{pid}/withdraw")
    assert_flash(ac, "Only pending applications can be withdrawn.", "warning")
    assert application_row(accepted, pid)["status"] == "accepted"


def test_withdraw_next_and_access():
    pid = STATE["pid"]
    sid = STATE["students"][3][0]
    c = client("student", sid)
    c.post(f"/projects/{pid}/apply")
    flashes(c)
    resp = c.post(f"/applications/{pid}/withdraw", data={"next": f"/projects/{pid}"})
    assert location(resp) == f"/projects/{pid}"
    assert_flash(c, "Your application was withdrawn.", "info")
    # an unsafe next falls back to my applications
    resp = c.post(f"/applications/{pid}/withdraw", data={"next": "https://example.com/"})
    assert location(resp) == "/applications"
    assert_redirect(client().post(f"/applications/{pid}/withdraw"), "/login")
    assert client("faculty", FACULTY).post(f"/applications/{pid}/withdraw").status_code == 403


def test_cleanup():
    cleanup_test_data()
    pid = STATE.get("pid")
    if pid is not None:
        assert not dev_sql("SELECT 1 FROM project WHERE project_id = %s", (pid,))
        assert not dev_sql("SELECT 1 FROM notification WHERE related_project_id = %s", (pid,))
    assert not dev_sql("SELECT 1 FROM notification WHERE content LIKE %s",
                       ('%"' + TEST_PREFIX + "%",))


TESTS = [
    test_setup_project, test_apply_success, test_apply_refusals, test_apply_not_open,
    test_apply_database_guard, test_member_cannot_apply_again, test_mine_shows_test_project,
    test_withdraw, test_withdraw_next_and_access, test_cleanup,
]


def main():
    cleanup_test_data()        # leftovers of an interrupted run
    return run_tests("BE-2 applications", TESTS, cleanup=cleanup_test_data)


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
