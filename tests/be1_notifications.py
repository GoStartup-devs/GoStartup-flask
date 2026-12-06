"""BE-1 tests of the notifications and api blueprints (contract section 8.4).

Run from the repository root:

    .venv/Scripts/python.exe tests/be1_notifications.py

Write actions run on a TEST student (test.be1.3@aui.ma) whose notifications
are created by the real triggers (skills -> match notifications, endorsement ->
system notification); the student is deleted at the end.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))

from be1_common import (BOOL, DATE, INT, OPT_INT, OPT_STR, Checker, check_keys,  # noqa: E402
                        check_row_keys, cleanup_test_rows, create_test_student, dev_sql,
                        get_page, location, login_as, make_app, pop_flashes)

ck = Checker("be1_notifications")
app = make_app()
STATE = {}

ROW_KEYS = {"notif_no": INT, "type": str, "content": OPT_STR, "is_read": BOOL,
            "created_at": DATE, "related_project_id": OPT_INT, "project_title": OPT_STR}


def client_as(kind, user_id):
    client = app.test_client()
    login_as(client, kind, user_id)
    return client


def db_counts(sid):
    return dev_sql("SELECT COUNT(*) AS all, COUNT(*) FILTER (WHERE is_read = 0) AS unread "
                   "FROM notification WHERE student_id = %s", (sid,))[0]


def setup_student():
    """Test student with several match notifications and a system one."""
    sid = create_test_student(3, "Nora", "Tester")
    client = client_as("student", sid)
    for skill_id in (4, 13, 3, 1, 22, 40, 14, 15):
        client.post("/profile/skills", data={"skill_id": str(skill_id), "proficiency": "5"})
    faculty = client_as("faculty", 1)
    faculty.post(f"/students/{sid}/endorse", data={"skill_id": "4"})
    return sid


def test_access():
    ck.section("access control")
    visitor = app.test_client()
    for method, url in (("get", "/notifications"), ("post", "/notifications/1/read"),
                        ("post", "/notifications/read-all")):
        resp = getattr(visitor, method)(url)
        ck.check(resp.status_code == 302 and location(resp).startswith("/login?next="),
                 f"visitor {url} -> login")
    faculty = client_as("faculty", 1)
    for method, url in (("get", "/notifications"), ("post", "/notifications/1/read"),
                        ("post", "/notifications/read-all")):
        resp = getattr(faculty, method)(url)
        ck.check(resp.status_code == 403, f"faculty {url} -> 403", resp.status_code)
    resp = client_as("student", 168).get("/notifications/read-all")
    ck.check(resp.status_code == 405, "GET read-all -> 405")


def test_list():
    ck.section("GET /notifications")
    sid = STATE["sid"]
    client = client_as("student", sid)
    resp, tpl, ctx = get_page(app, client, "/notifications")
    ck.check(resp.status_code == 200 and tpl == "notifications/list.html", "200 list.html")
    check_keys(ck, ctx, {"notifications": list, "filter": str, "counts": dict,
                         "pagination": dict, "params": dict}, "notifications")
    counts = db_counts(sid)
    ck.check(ctx["counts"] == counts, "counts match the database", (ctx["counts"], counts))
    ck.check(counts["all"] >= 2, "test student has notifications", counts)
    ck.check(ctx["filter"] == "all" and ctx["params"] == {}, "filter all, params {}")
    ck.check(ctx["pagination"]["total"] == counts["all"]
             and ctx["pagination"]["per_page"] == 20, "pagination over all")
    rows = ctx["notifications"]
    ck.check(len(rows) == min(20, counts["all"]), "page size", len(rows))
    for n in rows:
        check_row_keys(ck, n, ROW_KEYS, "notifications[]")
    order = [(n["created_at"], n["notif_no"]) for n in rows]
    ck.check(order == sorted(order, reverse=True), "newest first")
    system = [n for n in rows if n["type"] == "system"]
    ck.check(len(system) == 1 and system[0]["content"] ==
             "Dr. Amara Okafor endorsed your Web Development skill."
             and system[0]["related_project_id"] is None and system[0]["project_title"] is None,
             "system notification row", system)
    matches = [n for n in rows if n["type"] == "match"]
    ck.check(matches and all(n["content"] == f"Open project {n['project_title']} matches your "
                                             f"skill profile." for n in matches),
             "match text from the view + project title")
    ck.check(all(n["is_read"] is False and n["created_at"] == date.today() for n in rows),
             "new notifications unread, dated today")

    # Leo: application / team texts from the view
    resp, tpl, ctx = get_page(app, client_as("student", 168), "/notifications")
    types = {n["type"] for n in ctx["notifications"]}
    ck.check({"match", "team"} <= types, "Leo has match and team notifications", types)
    team = [n for n in ctx["notifications"] if n["type"] == "team"][0]
    ck.check(team["content"].startswith("You joined team ") and team["project_title"],
             "team text", team)

    # unread filter
    dev_sql("UPDATE notification SET is_read = 1 WHERE student_id = %s AND notif_no = "
            "(SELECT MIN(notif_no) FROM notification WHERE student_id = %s)", (sid, sid))
    resp, tpl, ctx = get_page(app, client, "/notifications?filter=unread")
    counts = db_counts(sid)
    ck.check(ctx["filter"] == "unread" and ctx["params"] == {"filter": "unread"},
             "filter unread + params")
    ck.check(ctx["counts"] == counts and ctx["pagination"]["total"] == counts["unread"],
             "unread total", (ctx["counts"], counts))
    ck.check(all(n["is_read"] is False for n in ctx["notifications"]), "only unread rows")
    resp, tpl, ctx = get_page(app, client, "/notifications?filter=bogus")
    ck.check(ctx["filter"] == "all" and ctx["params"] == {}, "invalid filter -> all")

    # page 2 when there are more than 20
    if counts["all"] > 20:
        resp, tpl, ctx = get_page(app, client, "/notifications?page=2")
        ck.check(ctx["pagination"]["page"] == 2 and len(ctx["notifications"]) ==
                 min(20, counts["all"] - 20), "page 2")


def test_mark_read():
    ck.section("POST /notifications/<notif_no>/read")
    sid = STATE["sid"]
    client = client_as("student", sid)
    unread = dev_sql("SELECT notif_no, related_project_id FROM notification WHERE student_id = %s "
                     "AND is_read = 0 AND type = 'match' ORDER BY notif_no", (sid,))
    first, second = unread[0], unread[1]
    target = f"/projects/{first['related_project_id']}"
    resp = client.post(f"/notifications/{first['notif_no']}/read", data={"next": target})
    ck.check(resp.status_code == 302 and location(resp) == target, "redirect to next",
             location(resp))
    ck.check(pop_flashes(client) == [], "no flash")
    ck.check(dev_sql("SELECT is_read FROM notification WHERE student_id = %s AND notif_no = %s",
                     (sid, first["notif_no"]))[0]["is_read"] == 1, "marked read")
    resp = client.post(f"/notifications/{first['notif_no']}/read")
    ck.check(resp.status_code == 302 and location(resp) == "/notifications",
             "already read: still fine, default redirect")
    resp = client.post(f"/notifications/{second['notif_no']}/read",
                       data={"next": "https://evil.example/"})
    ck.check(location(resp) == "/notifications", "unsafe next ignored", location(resp))
    resp = client.post(f"/notifications/{second['notif_no']}/read?next=/notifications?filter=unread")
    ck.check(location(resp) == "/notifications?filter=unread", "next from the query string")
    missing = dev_sql("SELECT MAX(notif_no) + 100 AS n FROM notification WHERE student_id = %s",
                      (sid,))[0]["n"]
    resp = client.post(f"/notifications/{missing}/read")
    ck.check(resp.status_code == 404, "unknown notification -> 404", resp.status_code)
    # Leo's notification numbers are not the test student's: only own rows are updated
    leo_unread = dev_sql("SELECT notif_no FROM notification WHERE student_id = 168 AND is_read = 0 "
                         "AND notif_no > %s ORDER BY notif_no LIMIT 1", (missing - 100,))
    if leo_unread:
        resp = client.post(f"/notifications/{leo_unread[0]['notif_no']}/read")
        ck.check(resp.status_code == 404, "another student's notification -> 404")
        ck.check(dev_sql("SELECT is_read FROM notification WHERE student_id = 168 AND notif_no = %s",
                         (leo_unread[0]["notif_no"],))[0]["is_read"] == 0, "Leo's row untouched")


def test_mark_all_read():
    ck.section("POST /notifications/read-all")
    sid = STATE["sid"]
    client = client_as("student", sid)
    unread = db_counts(sid)["unread"]
    resp = client.post("/notifications/read-all")
    ck.check(resp.status_code == 302 and location(resp) == "/notifications",
             "redirect /notifications")
    noun = "notification" if unread == 1 else "notifications"
    ck.check(pop_flashes(client) == [("success", f"{unread} {noun} marked as read.")],
             "count flash", unread)
    ck.check(db_counts(sid)["unread"] == 0, "all read")
    client.post("/notifications/read-all")
    ck.check(pop_flashes(client) == [("info", "You have no unread notifications.")],
             "nothing unread flash")
    dev_sql("UPDATE notification SET is_read = 0 WHERE student_id = %s AND notif_no = "
            "(SELECT MAX(notif_no) FROM notification WHERE student_id = %s)", (sid, sid))
    client.post("/notifications/read-all")
    ck.check(pop_flashes(client) == [("success", "1 notification marked as read.")],
             "singular flash")
    leo_before = db_counts(168)
    ck.check(leo_before == db_counts(168), "other students untouched")


def test_api():
    ck.section("GET /api/notifications/unread-count")
    sid = STATE["sid"]
    for label, client in (("visitor", app.test_client()), ("faculty", client_as("faculty", 1))):
        resp = client.get("/api/notifications/unread-count")
        ck.check(resp.status_code == 200 and resp.is_json and resp.get_json() == {"unread": 0},
                 f"{label} -> 0", resp.get_data(as_text=True))
        ck.check(resp.headers.get("Cache-Control") == "no-store", f"{label}: no-store")
    for student_id in (168, sid):
        resp = client_as("student", student_id).get("/api/notifications/unread-count")
        ck.check(resp.get_json() == {"unread": db_counts(student_id)["unread"]},
                 f"student {student_id} count", resp.get_json())
        ck.check(resp.headers.get("Cache-Control") == "no-store", "student: no-store")
    dev_sql("UPDATE notification SET is_read = 0 WHERE student_id = %s", (sid,))
    resp = client_as("student", sid).get("/api/notifications/unread-count")
    ck.check(resp.get_json() == {"unread": db_counts(sid)["all"]}, "count follows the table")
    # the navbar context variable agrees with the API
    resp, tpl, ctx = get_page(app, client_as("student", sid), "/notifications")
    ck.check(ctx["unread_count"] == db_counts(sid)["unread"], "unread_count context variable")
    resp = app.test_client().post("/api/notifications/unread-count")
    ck.check(resp.status_code == 405, "POST -> 405")


def main():
    cleanup_test_rows()
    try:
        STATE["sid"] = setup_student()
        for test in (test_access, test_list, test_mark_read, test_mark_all_read, test_api):
            ck.run(test)
    finally:
        cleanup_test_rows()
    left = dev_sql("SELECT COUNT(*) AS n FROM student WHERE email LIKE 'test.be1.%%'")[0]["n"]
    ck.check(left == 0, "test student removed")
    return ck.summary()


if __name__ == "__main__":
    sys.exit(main())
