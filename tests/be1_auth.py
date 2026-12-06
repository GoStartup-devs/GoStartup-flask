"""BE-1 tests of the auth blueprint (contract section 8.2).

Run from the repository root:

    .venv/Scripts/python.exe tests/be1_auth.py
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))

from be1_common import (Checker, check_keys, cleanup_test_rows, dev_sql, get_page,  # noqa: E402
                        location, login_as, make_app, pop_flashes, post_page, session_user)

ck = Checker("be1_auth")
app = make_app()

LEO = {"kind": "student", "id": 168, "name": "Leo Silva", "email": "leo.silva@aui.ma"}
AMARA = {"kind": "faculty", "id": 1, "name": "Dr. Amara Okafor", "email": "amara.okafor@aui.ma"}


def login_post(data, client=None):
    client = client or app.test_client()
    resp, tpl, ctx = post_page(app, client, "/login", data)
    return client, resp, tpl, ctx


def test_login_get():
    ck.section("GET /login")
    client = app.test_client()
    resp, tpl, ctx = get_page(app, client, "/login?next=/dashboard")
    ck.check(resp.status_code == 200, "status 200", resp.status_code)
    ck.check(tpl == "auth/login.html", "template auth/login.html", tpl)
    check_keys(ck, ctx, {"form": dict, "errors": dict, "demo_accounts": list}, "login")
    ck.check(ctx["form"] == {"email": "", "kind": "student", "next": "/dashboard"},
             "form defaults with next", ctx["form"])
    ck.check(ctx["errors"] == {}, "no errors on GET")

    accounts = ctx["demo_accounts"]
    ck.check(len(accounts) == 5, "5 demo accounts", len(accounts))
    ck.check([a["kind"] for a in accounts].count("student") == 3, "3 student accounts")
    ck.check([a["kind"] for a in accounts].count("faculty") == 2, "2 faculty accounts")
    ck.check(len({(a["kind"], a["email"]) for a in accounts}) == len(accounts), "no duplicates")
    for a in accounts:
        ck.check(set(a) == {"kind", "name", "email", "note"}, "demo account keys", a)
        ck.check(all(isinstance(a[k], str) and a[k] for k in a), "demo account values", a)
    ck.check(accounts[0]["email"] == "leo.silva@aui.ma", "first account is Leo Silva")
    ck.check(accounts[0]["note"] == "7 skills, endorsed by faculty", "Leo note",
             accounts[0]["note"])
    ck.check(any(a["email"] == "amara.okafor@aui.ma" and a["note"] == "Economics"
                 for a in accounts), "faculty 1 Dr. Amara Okafor listed")
    top_creator = dev_sql("SELECT s.email FROM project AS p JOIN student AS s "
                          "ON s.student_id = p.creator_id WHERE p.status = 'open' "
                          "AND s.student_id <> 168 GROUP BY s.student_id, s.email "
                          "ORDER BY COUNT(*) DESC, s.student_id LIMIT 1")[0]["email"]
    ck.check(accounts[1]["email"] == top_creator, "second: creator of most open projects")

    resp, tpl, ctx = get_page(app, client, "/login")
    ck.check(ctx["form"]["next"] == "", "next '' when absent")
    for bad in ("http://evil.example/x", "//evil.example", "javascript:alert(1)"):
        resp, tpl, ctx = get_page(app, client, "/login?next=" + bad)
        ck.check(ctx["form"]["next"] == "", f"unsafe next dropped: {bad}", ctx["form"]["next"])


def test_login_errors():
    ck.section("POST /login validation")
    cases = [
        ({"email": "", "kind": "student"}, "Please enter your AUI email address."),
        ({"email": "   ", "kind": "student"}, "Please enter your AUI email address."),
        ({"email": "leo.silva@gmail.com", "kind": "student"},
         "Use your AUI email address (name@aui.ma)."),
        ({"email": "@aui.ma", "kind": "student"}, "Use your AUI email address (name@aui.ma)."),
        ({"email": "nobody.here@aui.ma", "kind": "student"},
         "No account found for this email address."),
        # faculty choice looks only in the faculty table
        ({"email": "leo.silva@aui.ma", "kind": "faculty"},
         "No account found for this email address."),
    ]
    for data, message in cases:
        client, resp, tpl, ctx = login_post(dict(data, next="/projects"))
        ck.check(resp.status_code == 200 and tpl == "auth/login.html",
                 f"re-render for {data['email']!r}", (resp.status_code, tpl))
        if ctx:
            ck.check(ctx["errors"].get("email") == message, f"message for {data['email']!r}",
                     ctx["errors"])
            ck.check(ctx["form"]["kind"] == data["kind"], "kind kept")
            ck.check(ctx["form"]["next"] == "/projects", "next kept")
            ck.check(ctx["form"]["email"] == data["email"].strip().lower(), "email kept")
            ck.check(isinstance(ctx["demo_accounts"], list), "demo_accounts on re-render")
        ck.check(session_user(client) is None, "no session created")


def test_login_success():
    ck.section("POST /login success")
    client, resp, _, _ = login_post({"email": "  LEO.Silva@AUI.MA ", "kind": "student", "next": ""})
    ck.check(resp.status_code == 302 and location(resp) == "/dashboard",
             "student -> /dashboard", (resp.status_code, location(resp)))
    ck.check(session_user(client) == LEO, "session user Leo", session_user(client))
    ck.check(pop_flashes(client) == [("success", "Welcome back, Leo!")], "welcome flash")

    # signed-in users are sent to the dashboard
    resp = client.get("/login")
    ck.check(resp.status_code == 302 and location(resp) == "/dashboard",
             "signed-in GET /login -> dashboard")
    resp = client.post("/login", data={"email": "amara.okafor@aui.ma"})
    ck.check(resp.status_code == 302 and session_user(client) == LEO,
             "signed-in POST /login ignored")

    # a faculty email found with the default kind (student table first, then faculty)
    client, resp, _, _ = login_post({"email": "amara.okafor@aui.ma", "kind": "student"})
    ck.check(session_user(client) == AMARA, "faculty found with kind=student",
             session_user(client))
    ck.check(pop_flashes(client) == [("success", "Welcome back, Dr. Amara Okafor!")],
             "faculty welcome flash")

    # the dual emails
    client, resp, _, _ = login_post({"email": "maria.gonzalez@aui.ma", "kind": "student"})
    user = session_user(client)
    ck.check(user and user["kind"] == "student" and user["id"] == 580, "dual email -> student 580",
             user)
    client, resp, _, _ = login_post({"email": "maria.gonzalez@aui.ma", "kind": "faculty"})
    user = session_user(client)
    ck.check(user and user["kind"] == "faculty" and user["id"] == 19,
             "dual email + faculty -> faculty 19", user)

    # next handling
    client, resp, _, _ = login_post({"email": "leo.silva@aui.ma", "next": "/projects/3"})
    ck.check(location(resp) == "/projects/3", "safe next followed", location(resp))
    for bad in ("//evil.example", "http://evil.example", "https://evil.example/a"):
        client, resp, _, _ = login_post({"email": "leo.silva@aui.ma", "next": bad})
        ck.check(location(resp) == "/dashboard", f"unsafe next ignored: {bad}", location(resp))

    # unknown kind value behaves like student
    client, resp, _, _ = login_post({"email": "leo.silva@aui.ma", "kind": "admin"})
    ck.check(session_user(client) == LEO, "unknown kind -> student lookup")

    # visitor redirected to sign-in with next, then back
    client = app.test_client()
    resp = client.get("/profile")
    ck.check(resp.status_code == 302 and location(resp) == "/login?next=/profile",
             "visitor /profile -> /login?next=/profile", location(resp))
    resp = client.post("/login", data={"email": "leo.silva@aui.ma", "next": "/profile"})
    ck.check(location(resp) == "/profile", "returns to next after sign-in")


def test_register():
    ck.section("GET/POST /register")
    client = app.test_client()
    resp, tpl, ctx = get_page(app, client, "/register")
    ck.check(resp.status_code == 200 and tpl == "auth/register.html", "GET 200 register.html")
    check_keys(ck, ctx, {"form": dict, "errors": dict}, "register")
    ck.check(ctx["form"] == {"first_name": "", "last_name": "", "email": "", "birth_date": ""},
             "empty form", ctx["form"])
    ck.check(ctx["errors"] == {}, "no errors")

    resp, tpl, ctx = post_page(app, client, "/register", {})
    ck.check(resp.status_code == 200 and tpl == "auth/register.html", "empty POST re-renders")
    ck.check(ctx["errors"] == {
        "first_name": "First name is required.",
        "last_name": "Last name is required.",
        "email": "Please enter your AUI email address.",
        "birth_date": "Enter a valid birth date (you must be at least 15 years old)."},
        "all required messages", ctx["errors"])

    today = date.today()
    too_young = date(today.year - 10, 1, 1).isoformat()
    exactly_15 = date(today.year - 15, today.month, min(today.day, 28)).isoformat()
    cases = [
        ({"first_name": "A" * 31}, "first_name", "First name must be at most 30 characters."),
        ({"last_name": "B" * 31}, "last_name", "Last name must be at most 30 characters."),
        ({"email": "someone@gmail.com"}, "email", "Use your AUI email address (name@aui.ma)."),
        ({"email": "leo.silva@aui.ma"}, "email", "An account with this email already exists."),
        ({"email": "Amara.Okafor@aui.ma"}, "email", "An account with this email already exists."),
        ({"birth_date": too_young}, "birth_date",
         "Enter a valid birth date (you must be at least 15 years old)."),
        ({"birth_date": "1899-12-31"}, "birth_date",
         "Enter a valid birth date (you must be at least 15 years old)."),
        ({"birth_date": "2004-02-30"}, "birth_date",
         "Enter a valid birth date (you must be at least 15 years old)."),
        ({"birth_date": "not a date"}, "birth_date",
         "Enter a valid birth date (you must be at least 15 years old)."),
    ]
    valid = {"first_name": "Testa", "last_name": "Beone", "email": "test.be1.1@aui.ma",
             "birth_date": "2004-03-15"}
    for change, field, message in cases:
        data = dict(valid, **change)
        resp, tpl, ctx = post_page(app, client, "/register", data)
        ck.check(resp.status_code == 200, f"{field} error re-renders", resp.status_code)
        if ctx:
            ck.check(ctx["errors"] == {field: message}, f"{field}: {message}", ctx["errors"])
            ck.check(ctx["form"]["first_name"] == data["first_name"].strip(), "values kept")
    ck.check(dev_sql("SELECT COUNT(*) AS n FROM student WHERE email = 'test.be1.1@aui.ma'")[0]["n"]
             == 0, "nothing inserted by invalid posts")

    resp, tpl, ctx = post_page(app, client, "/register", dict(valid, birth_date=exactly_15))
    ck.check(resp.status_code == 302, "exactly 15 years old is accepted", resp.status_code)
    dev_sql("DELETE FROM student WHERE email = 'test.be1.1@aui.ma'")

    client = app.test_client()
    max_before = dev_sql("SELECT MAX(student_id) AS m FROM student")[0]["m"]
    resp = client.post("/register", data=dict(valid, email="  TEST.BE1.1@aui.ma",
                                              first_name=" Testa "))
    ck.check(resp.status_code == 302 and location(resp) == "/profile", "success -> /profile",
             (resp.status_code, location(resp)))
    row = dev_sql("SELECT student_id, first_name, last_name, email, birth_date FROM student "
                  "WHERE email = 'test.be1.1@aui.ma'")
    ck.check(len(row) == 1, "student row inserted")
    if row:
        row = row[0]
        ck.check(row["student_id"] > max_before, "student_id = MAX + 1", row["student_id"])
        ck.check(row["first_name"] == "Testa" and row["birth_date"] == date(2004, 3, 15),
                 "values stored (trimmed)", row)
        ck.check(session_user(client) == {"kind": "student", "id": row["student_id"],
                                          "name": "Testa Beone", "email": "test.be1.1@aui.ma"},
                 "signed in as the new student", session_user(client))
    ck.check(pop_flashes(client) == [("success", "Welcome to GoStartup, Testa! Add your skills so "
                                                 "we can match you with projects.")],
             "welcome flash")
    resp = client.get("/register")
    ck.check(resp.status_code == 302 and location(resp) == "/dashboard",
             "signed-in GET /register -> dashboard")
    resp, tpl, ctx = get_page(app, client, "/profile")
    ck.check(resp.status_code == 200 and ctx["student"]["email"] == "test.be1.1@aui.ma",
             "new student's profile renders")

    # duplicate after registration (now in the table)
    resp, tpl, ctx = post_page(app, app.test_client(), "/register", valid)
    ck.check(ctx and ctx["errors"].get("email") == "An account with this email already exists.",
             "duplicate of the new account refused")
    cleanup_test_rows()


def test_logout_and_csrf():
    ck.section("POST /logout and CSRF")
    client = app.test_client()
    login_as(client, "student", 168)
    resp = client.post("/logout")
    ck.check(resp.status_code == 302 and location(resp) == "/", "logout -> /", location(resp))
    ck.check(session_user(client) is None, "session cleared")
    ck.check(pop_flashes(client) == [("info", "You have been signed out.")], "sign-out flash")
    resp = client.get("/logout")
    ck.check(resp.status_code == 405, "GET /logout -> 405", resp.status_code)
    resp = client.get("/dashboard")
    ck.check(resp.status_code == 302 and location(resp).startswith("/login"),
             "after logout protected page redirects to login")

    csrf_app = make_app(CSRF_ENABLED=True)
    client = csrf_app.test_client()
    login_as(client, "student", 168)
    resp = client.post("/logout")
    ck.check(resp.status_code == 400, "logout without CSRF token -> 400", resp.status_code)
    ck.check(session_user(client) is not None, "still signed in after rejected POST")
    resp = client.post("/logout", data={"csrf_token": "test-csrf-token"})
    ck.check(resp.status_code == 302, "logout with CSRF token -> 302", resp.status_code)
    client = csrf_app.test_client()
    client.get("/login")   # creates the session token
    with client.session_transaction() as sess:
        token = sess.get("csrf_token")
    resp = client.post("/login", data={"email": "leo.silva@aui.ma", "csrf_token": token})
    ck.check(resp.status_code == 302 and session_user(client) == LEO,
             "login with the form token works")
    resp = csrf_app.test_client().post("/login", data={"email": "leo.silva@aui.ma"})
    ck.check(resp.status_code == 400, "login without token -> 400")


def main():
    cleanup_test_rows()
    for test in (test_login_get, test_login_errors, test_login_success, test_register,
                 test_logout_and_csrf):
        ck.run(test)
    cleanup_test_rows()
    return ck.summary()


if __name__ == "__main__":
    sys.exit(main())
