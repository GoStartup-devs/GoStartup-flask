"""FE-2 route test: every FE-2 page through the real routes with the Flask test
client on gostartup_dev, for a visitor, student 168, the owner of project 3
(student 821) and faculty 1. Also posts the project form (validation errors,
then a valid project), edits it, applies to it as another student, accepts the
applicant into a new team and removes them, checking the pages after each step.
Everything the script creates is deleted at the end.

Run from the repository root:
    .venv/Scripts/python.exe tests/fe2_routes.py [output_dir]

Rendered pages are written to <output_dir> (default: <system temp>/gostartup_fe2_routes).
"""
import os
import re
import sys
import tempfile
import time
from datetime import date, timedelta

from helpers import captured_templates, dev_sql, login_as, make_app  # noqa: E402
from fe2_render import check_html  # noqa: E402

TEST_TITLE = "TEST FE2 Campus Compost Tracker"
OWNER_ID = 821          # creator of open project 3
STUDENT_ID = 168        # Leo Silva
APPLICANT_ID = 1        # applies to the test project
FACULTY_ID = 1

failures = []
OUT = None


def record(ok, label, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {label}{(' - ' + detail) if detail and not ok else ''}")
    if not ok:
        failures.append(f"{label}: {detail}")


def save(name, html):
    with open(os.path.join(OUT, re.sub(r"[^a-z0-9_]+", "_", name.lower()) + ".html"), "w",
              encoding="utf-8") as fh:
        fh.write(html)


def get_page(app, client, url, template, label, expect=200, needles=()):
    """GET url, check status, template, HTML sanity and some expected text."""
    start = time.perf_counter()
    with captured_templates(app) as rendered:
        resp = client.get(url)
    ms = (time.perf_counter() - start) * 1000
    if resp.status_code != expect:
        record(False, label, f"GET {url} -> {resp.status_code}, expected {expect}")
        return None
    if expect != 200:
        record(True, f"{label} ({resp.status_code})")
        return resp
    html = resp.get_data(as_text=True)
    save(label, html)
    names = [name for name, _ in rendered]
    problems = []
    if template and template not in names:
        problems.append(f"rendered {names}, expected {template}")
    _, html_problems = check_html(html)
    problems += html_problems
    problems += [f"missing {n!r}" for n in needles if n not in html]
    record(not problems, f"{label} [{ms:.0f} ms]", "; ".join(problems))
    return html


def client_for(app, kind=None, user_id=None):
    client = app.test_client()
    if kind:
        login_as(client, kind, user_id)
    return client


def first_value(sql, params=None):
    rows = dev_sql(sql, params)
    return list(rows[0].values())[0] if rows else None


def cleanup():
    """Delete the test project(s) (children and project notifications cascade)
    and the owner's system notifications about them."""
    dev_sql("DELETE FROM notification WHERE type = 'system' AND content LIKE %s",
            (f'%"{TEST_TITLE}%',))
    dev_sql("DELETE FROM project WHERE title LIKE %s", (TEST_TITLE + "%",))


def main():
    global OUT
    OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                          os.path.join(tempfile.gettempdir(), "gostartup_fe2_routes"))
    os.makedirs(OUT, exist_ok=True)
    app = make_app()
    cleanup()  # leftovers of an interrupted run

    visitor = client_for(app)
    student = client_for(app, "student", STUDENT_ID)
    owner = client_for(app, "student", OWNER_ID)
    faculty = client_for(app, "faculty", FACULTY_ID)
    applicant = client_for(app, "student", APPLICANT_ID)

    pending_pid = first_value("SELECT project_id FROM application WHERE student_id = %s "
                              "AND status = 'pending' ORDER BY project_id LIMIT 1", (STUDENT_ID,))
    member_pid = first_value("SELECT project_id FROM membership AS m WHERE student_id = %s AND "
                             "NOT EXISTS (SELECT 1 FROM project AS p WHERE p.project_id = m.project_id "
                             "AND p.creator_id = %s) ORDER BY project_id LIMIT 1",
                             (STUDENT_ID, STUDENT_ID))
    print(f"(student {STUDENT_ID}: pending application on project {pending_pid}, "
          f"member of project {member_pid})\n")

    # ---------------------------------------------------------------- visitor
    print("== visitor")
    get_page(app, visitor, "/projects", "projects/list.html", "visitor projects list",
             needles=("Sign in to see your match",))
    get_page(app, visitor, "/projects?q=app&status=all&sort=deadline&project_type=startup",
             "projects/list.html", "visitor projects filtered")
    get_page(app, visitor, "/projects?skill_id=3&page=2", "projects/list.html",
             "visitor projects skill page 2")
    get_page(app, visitor, "/projects?q=zzzz-no-match", "projects/list.html",
             "visitor projects empty", needles=("Clear filters",))
    get_page(app, visitor, "/projects/3", "projects/detail.html", "visitor detail 3",
             needles=("Sign in to apply",))
    get_page(app, visitor, "/insights", "insights/index.html", "visitor insights",
             needles=('id="q11"', 'id="q20"', "bar__fill"))
    get_page(app, visitor, "/dashboard", None, "visitor dashboard redirects", expect=302)
    get_page(app, visitor, "/applications", None, "visitor applications redirect", expect=302)

    # ---------------------------------------------------------------- student 168
    print("== student 168")
    get_page(app, student, "/dashboard", "dashboard.html", "student dashboard",
             needles=("Recommended for you", "Pending applications", "quick-action"))
    get_page(app, student, "/projects", "projects/list.html", "student projects list",
             needles=('name="matching"', "% match"))
    get_page(app, student, "/projects?matching=1&sort=match", "projects/list.html",
             "student projects qualifying by match",
             needles=('name="matching" value="1" checked', 'name="sort" value="match" checked'))
    get_page(app, student, "/projects/3", "projects/detail.html", "student detail 3",
             needles=("Your match", "req-item", "min 3"))
    if pending_pid:
        get_page(app, student, f"/projects/{pending_pid}", "projects/detail.html",
                 "student detail pending application",
                 needles=(f'/applications/{pending_pid}/withdraw', "Your application"))
    if member_pid:
        get_page(app, student, f"/projects/{member_pid}", "projects/detail.html",
                 "student detail member project")
    get_page(app, student, "/projects/new", "projects/form.html", "student new project form",
             needles=('name="req-0-skill_id"', "req-__INDEX__-skill_id"))
    get_page(app, student, "/applications", "applications/mine.html", "student applications")
    for status in ("pending", "accepted", "rejected"):
        get_page(app, student, f"/applications?status={status}", "applications/mine.html",
                 f"student applications {status}")
    get_page(app, student, "/insights", "insights/index.html", "student insights")
    get_page(app, student, "/projects/3/manage", None, "student manage other's project", expect=403)
    get_page(app, student, "/projects/3/edit", None, "student edit other's project", expect=403)

    # ---------------------------------------------------------------- owner 821
    print("== owner 821")
    get_page(app, owner, "/projects/3", "projects/detail.html", "owner detail 3",
             needles=("Manage applications", "/projects/3/manage", "/projects/3/edit"))
    get_page(app, owner, "/projects/3/edit", "projects/form.html", "owner edit 3",
             needles=('name="status"', "Save changes", "cannot be changed"))
    get_page(app, owner, "/projects/3/manage", "projects/manage.html", "owner manage 3",
             needles=('id="teams"', "/projects/3/teams"))
    for status in ("pending", "accepted", "rejected"):
        get_page(app, owner, f"/projects/3/manage?status={status}", "projects/manage.html",
                 f"owner manage 3 {status}")
    get_page(app, owner, "/dashboard", "dashboard.html", "owner dashboard",
             needles=("/projects/3/manage", "notified"))

    # ---------------------------------------------------------------- faculty 1
    print("== faculty 1")
    get_page(app, faculty, "/dashboard", "dashboard_faculty.html", "faculty dashboard",
             needles=("Find students to endorse",))
    get_page(app, faculty, "/projects", "projects/list.html", "faculty projects list")
    get_page(app, faculty, "/projects/3", "projects/detail.html", "faculty detail 3",
             needles=("Only students can apply",))
    get_page(app, faculty, "/insights", "insights/index.html", "faculty insights")
    get_page(app, faculty, "/projects/new", None, "faculty new project", expect=403)
    get_page(app, faculty, "/applications", None, "faculty applications", expect=403)

    # ---------------------------------------------------------------- project form POST
    print("== project form round trip (student 168)")
    deadline = (date.today() + timedelta(days=30)).isoformat()
    try:
        bad = {"title": "", "description": "x", "deadline": "2000-01-01",
               "project_type": "startup", "company_name": "", "sponsor_id": "",
               "req-0-skill_id": "3", "req-0-min_proficiency": "4", "req-0-is_mandatory": "1",
               "req-4-skill_id": "", "req-4-min_proficiency": "3",
               "req-9-skill_id": "3", "req-9-min_proficiency": "2"}
        with captured_templates(app) as rendered:
            resp = student.post("/projects/new", data=bad)
        html = resp.get_data(as_text=True)
        save("post new invalid", html)
        rows = rendered[-1][1]["requirements"] if rendered else []
        problems = []
        if resp.status_code != 200:
            problems.append(f"status {resp.status_code}")
        for needle in ("Title is required.", "The deadline cannot be in the past.",
                       "Company name is required", "Each skill can only be listed once.",
                       'name="req-2-skill_id"', 'data-next-index="3"',
                       'value="startup" data-project-type checked'):
            if needle not in html:
                problems.append(f"missing {needle!r}")
        if 'name="req-3-skill_id"' in html:
            problems.append("rows not re-indexed 0..2")
        if len(rows) != 3:
            problems.append(f"expected 3 rows back, got {len(rows)}")
        problems += check_html(html)[1]
        record(not problems, "POST /projects/new with errors re-renders 3 rows 0..2",
               "; ".join(problems))

        good = {"title": TEST_TITLE, "description": "Line one.\r\nLine two & <b>tags</b>.",
                "deadline": deadline, "project_type": "student", "course_name": "CSC 3326",
                "company_name": "", "sponsor_id": "1", "team_name": "",
                # gaps in the indexes are allowed; the empty row is ignored
                "req-0-skill_id": "3", "req-0-min_proficiency": "5", "req-0-is_mandatory": "1",
                "req-2-skill_id": "", "req-2-min_proficiency": "3",
                "req-5-skill_id": "12", "req-5-min_proficiency": "5"}
        resp = student.post("/projects/new", data=good)
        location = resp.headers.get("Location", "")
        m = re.search(r"/projects/(\d+)$", location)
        record(resp.status_code == 302 and m, "POST /projects/new valid -> redirect to detail",
               f"{resp.status_code} {location}")
        if not m:
            return
        pid = int(m.group(1))
        reqs = dev_sql("SELECT skill_id, min_proficiency, is_mandatory FROM project_requirement "
                       "WHERE project_id = %s ORDER BY skill_id", (pid,))
        record([(r["skill_id"], r["min_proficiency"], r["is_mandatory"]) for r in reqs]
               == [(3, 5, 1), (12, 5, 0)], "requirements saved from req-0 and req-5", str(reqs))
        team = first_value("SELECT team_name FROM team WHERE project_id = %s AND team_no = 1", (pid,))
        record(team == (TEST_TITLE + " Core Team")[:50], "default team name", str(team))

        html = get_page(app, student, f"/projects/{pid}", "projects/detail.html",
                        "new project detail (owner)",
                        needles=("Project created!", "Manage applications", "Line two &amp; &lt;b&gt;tags"))
        html = get_page(app, student, f"/projects/{pid}/edit", "projects/form.html",
                        "new project edit form",
                        needles=('name="req-1-skill_id"', 'data-next-index="2"',
                                 'name="course_name"', '<option value="1" selected>'))

        edit_data = {"title": TEST_TITLE + " v2", "description": "Edited.", "deadline": deadline,
                     "status": "open", "course_name": "CSC 3326 Database Systems",
                     "sponsor_id": "",
                     "req-0-skill_id": "12", "req-0-min_proficiency": "4", "req-0-is_mandatory": "1",
                     "req-1-skill_id": "1", "req-1-min_proficiency": "2"}
        resp = student.post(f"/projects/{pid}/edit", data=edit_data)
        record(resp.status_code == 302 and resp.headers.get("Location", "").endswith(f"/projects/{pid}"),
               "POST edit -> redirect to detail", str(resp.status_code))
        reqs = dev_sql("SELECT skill_id, min_proficiency, is_mandatory FROM project_requirement "
                       "WHERE project_id = %s ORDER BY skill_id", (pid,))
        record([(r["skill_id"], r["min_proficiency"], r["is_mandatory"]) for r in reqs]
               == [(1, 2, 0), (12, 4, 1)], "edited requirements saved", str(reqs))
        resp = student.post(f"/projects/{pid}/edit", data=dict(edit_data, status="bogus", title=""))
        html = resp.get_data(as_text=True)
        save("post edit invalid", html)
        record(resp.status_code == 200 and "Choose a valid status." in html
               and "Title is required." in html and not check_html(html)[1],
               "POST edit with errors re-renders", str(resp.status_code))

        # manage page states: empty, pending applicant, accepted into a new team, removed
        get_page(app, student, f"/projects/{pid}/manage", "projects/manage.html",
                 "manage: no applications", needles=("No applications yet",))
        resp = applicant.post(f"/projects/{pid}/apply")
        record(resp.status_code == 302, "applicant applies", str(resp.status_code))
        get_page(app, applicant, f"/projects/{pid}", "projects/detail.html",
                 "applicant sees pending status", needles=("Withdraw application",))
        get_page(app, applicant, "/applications?status=pending", "applications/mine.html",
                 "applicant pending list", needles=(TEST_TITLE,))
        get_page(app, student, f"/projects/{pid}/manage", "projects/manage.html",
                 "manage: pending applicant",
                 needles=(f"/projects/{pid}/applications/{APPLICANT_ID}/accept",
                          'name="new_team_name"', 'name="role"', 'value="Member"'))
        resp = student.post(f"/projects/{pid}/teams", data={"team_name": "FE2 Design Squad"})
        record(resp.status_code == 302, "create team", str(resp.status_code))
        resp = student.post(f"/projects/{pid}/applications/{APPLICANT_ID}/accept",
                            data={"team_no": "new", "new_team_name": "FE2 Build Team",
                                  "role": "Developer"})
        record(resp.status_code == 302, "accept into a new team", str(resp.status_code))
        get_page(app, student, f"/projects/{pid}/manage", "projects/manage.html",
                 "manage: accepted member",
                 needles=("FE2 Build Team", "FE2 Design Squad",
                          f"/projects/{pid}/members/{APPLICANT_ID}/remove", "was accepted"))
        get_page(app, applicant, "/applications?status=accepted", "applications/mine.html",
                 "applicant accepted list", needles=("FE2 Build Team", "Developer"))
        get_page(app, applicant, "/dashboard", "dashboard.html", "applicant dashboard")
        get_page(app, student, "/dashboard", "dashboard.html", "owner dashboard with test project",
                 needles=(TEST_TITLE,))
        resp = student.post(f"/projects/{pid}/members/{APPLICANT_ID}/remove")
        record(resp.status_code == 302, "remove member", str(resp.status_code))
        get_page(app, student, f"/projects/{pid}/manage?status=rejected", "projects/manage.html",
                 "manage: rejected after removal", needles=("Rejected",))
    finally:
        cleanup()
        left = first_value("SELECT COUNT(*) FROM project WHERE title LIKE %s", (TEST_TITLE + "%",))
        left_n = first_value("SELECT COUNT(*) FROM notification WHERE content LIKE %s",
                             (f'%{TEST_TITLE}%',))
        record(left == 0 and left_n == 0, "cleanup: test project and notifications deleted",
               f"projects {left}, notifications {left_n}")

    print(f"\nPages written to {OUT}")
    if failures:
        print(f"\n{len(failures)} failure(s):")
        for f in failures:
            print(" -", f)
        sys.exit(1)
    print("All FE-2 route checks passed.")


if __name__ == "__main__":
    main()
