"""BE-2 project write paths: projects.new / edit (validation, permissions,
one-transaction creation), projects.manage and the owner actions accept,
reject, create_team and remove_member.

Creates projects titled "TEST BE2 ..." owned by student 1000 and deletes them
(with everything that cascades) at the end, even when a test fails.

Run from the repository root:
    .venv/Scripts/python.exe tests/be2_test_projects.py
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from be2_support import (APPLICATION_COUNTS_SPEC, NONE, SKILL_OPTION_SPEC,  # noqa: E402
                         TEST_PREFIX, assert_flash, assert_redirect,
                         check_context, check_dict, check_list, cleanup_test_data,
                         create_project, dev_sql, error_message_of, flashes, location,
                         login_as, make_test_app, project_form, render, run_tests,
                         students_with_skill, trigger_exists)

app = make_test_app()

OWNER = 1000          # Grace Morales, owner of the test projects
OTHER_STUDENT = 168   # Leo Silva, not the owner
FACULTY = 1
# 47 characters: the default team name (title + " Core Team") is cut to 50
TITLE = TEST_PREFIX + " Matching Platform For Student Startups"
STATE = {}            # ids shared between the ordered tests


def client(kind=None, user_id=None):
    c = app.test_client()
    if kind:
        login_as(c, kind, user_id)
    return c


def owner():
    return client("student", OWNER)


def future(days=30):
    return (date.today() + timedelta(days=days)).isoformat()


def past(days=3):
    return (date.today() - timedelta(days=days)).isoformat()


def test_count():
    return dev_sql("SELECT COUNT(*) AS n FROM project WHERE title LIKE %s",
                   (TEST_PREFIX + "%",))[0]["n"]


FORM_KEYS = ["mode", "project", "form", "requirements", "errors", "all_skills", "sponsors",
             "statuses", "min_deadline"]
FORM_SPEC = {k: str for k in ("title", "description", "deadline", "project_type",
                              "course_name", "company_name", "sponsor_id", "status",
                              "team_name")}
REQ_ROW_SPEC = {"skill_id": (int, NONE), "min_proficiency": int, "is_mandatory": bool}


def check_form_context(ctx, mode):
    check_context(ctx, FORM_KEYS, "form")
    assert ctx["mode"] == mode
    check_dict(ctx["form"], FORM_SPEC, "form.form")
    check_list(ctx["requirements"], REQ_ROW_SPEC, "form.requirements")
    assert ctx["requirements"], "requirements must never be empty"
    assert isinstance(ctx["errors"], dict)
    check_list(ctx["all_skills"], SKILL_OPTION_SPEC, "all_skills")
    assert set(ctx["sponsors"]) == {"faculty", "organization"}
    for kind in ("faculty", "organization"):
        check_list(ctx["sponsors"][kind], {"sponsor_id": int, "name": str, "detail": str},
                   f"sponsors.{kind}")
        names = [s["name"] for s in ctx["sponsors"][kind]]
        assert names == sorted(names)
    assert ctx["statuses"] == ["open", "in_progress", "completed"]


# --------------------------------------------------------------------------
# projects.new
# --------------------------------------------------------------------------

def test_new_get():
    name, ctx = render(app, owner(), "/projects/new")
    assert name == "projects/form.html"
    check_form_context(ctx, "new")
    assert ctx["project"] is None
    assert ctx["form"] == {"title": "", "description": "", "deadline": "",
                           "project_type": "student", "course_name": "", "company_name": "",
                           "sponsor_id": "", "status": "open", "team_name": ""}
    assert ctx["requirements"] == [{"skill_id": None, "min_proficiency": 3,
                                    "is_mandatory": True}]
    assert ctx["errors"] == {}
    assert ctx["min_deadline"] == date.today().isoformat()
    assert len(ctx["sponsors"]["faculty"]) == dev_sql(
        "SELECT COUNT(*) AS n FROM faculty")[0]["n"]


def test_new_access():
    assert_redirect(client().get("/projects/new"), "/login?next=/projects/new")
    fac = client("faculty", FACULTY)
    assert fac.get("/projects/new").status_code == 403
    assert fac.post("/projects/new", data=project_form(TITLE)).status_code == 403
    assert test_count() == 0


def test_new_field_errors():
    c = owner()
    data = project_form("", description="x" * 501, deadline="not-a-date",
                        project_type="other", sponsor_id="99999", team_name="t" * 51)
    name, ctx = render(app, c, "/projects/new", "post", data)
    assert name == "projects/form.html"
    check_form_context(ctx, "new")
    errors = ctx["errors"]
    assert errors["title"] == "Title is required."
    assert errors["description"] == "Description must be at most 500 characters."
    assert errors["deadline"] == "Enter a valid deadline."
    assert errors["project_type"] == "Choose a project type."
    assert errors["sponsor_id"] == "Choose a sponsor from the list."
    assert errors["team_name"] == "Team name must be at most 50 characters."
    assert "requirements" not in errors
    # submitted values are kept
    assert ctx["form"]["description"] == "x" * 501 and ctx["form"]["sponsor_id"] == "99999"
    assert ctx["form"]["project_type"] == "other" and ctx["form"]["deadline"] == "not-a-date"
    assert ctx["requirements"] == [{"skill_id": 3, "min_proficiency": 3, "is_mandatory": True}]

    cases = [
        (dict(title="T" * 101), "title", "Title must be at most 100 characters."),
        (dict(deadline=past()), "deadline", "The deadline cannot be in the past."),
        (dict(course_name=""), "course_name",
         "Course name is required for a student project (max 50 characters)."),
        (dict(course_name="c" * 51), "course_name",
         "Course name is required for a student project (max 50 characters)."),
        (dict(project_type="startup", company_name=""), "company_name",
         "Company name is required for a startup project (max 50 characters)."),
        (dict(sponsor_id="abc"), "sponsor_id", "Choose a sponsor from the list."),
    ]
    for overrides, field, message in cases:
        data = project_form(TITLE)
        data.update(overrides)
        _, ctx = render(app, c, "/projects/new", "post", data)
        assert ctx["errors"].get(field) == message, (field, ctx["errors"])
        assert len(ctx["errors"]) == 1, ctx["errors"]
    # a startup project does not need a course name (and vice versa)
    _, ctx = render(app, c, "/projects/new", "post",
                    project_form(TITLE, deadline="", project_type="startup",
                                 course_name="", company_name="Acme"))
    assert set(ctx["errors"]) == {"deadline"}
    assert test_count() == 0


def req_rows(*rows, start=0):
    """Requirement fields for (skill_id, min_proficiency, is_mandatory) tuples."""
    data = {}
    for n, (skill, level, mandatory) in enumerate(rows, start):
        data[f"req-{n}-skill_id"] = str(skill)
        data[f"req-{n}-min_proficiency"] = str(level)
        if mandatory:
            data[f"req-{n}-is_mandatory"] = "1"
    return data


def base_without_requirements(**overrides):
    data = project_form(TITLE, **overrides)
    for key in [k for k in data if k.startswith("req-")]:
        del data[key]
    return data


def test_new_requirement_errors():
    c = owner()
    cases = [
        (req_rows((999, 3, True)), "Choose skills from the list."),
        (req_rows(("abc", 3, True)), "Choose skills from the list."),
        (req_rows((3, 7, True)), "Minimum proficiency must be between 1 and 5."),
        (req_rows((3, 0, False)), "Minimum proficiency must be between 1 and 5."),
        (req_rows((3, 3, True), (3, 2, False)), "Each skill can only be listed once."),
        (req_rows(("", 3, True), ("", 2, False)), "Add at least one required skill."),
        ({}, "Add at least one required skill."),
        (req_rows(*[(s, 2, False) for s in range(1, 12)]),
         "A project can list at most 10 required skills."),
        # the first applicable message wins
        (req_rows((999, 9, True), (3, 3, True), (3, 3, True)), "Choose skills from the list."),
        (req_rows((3, 9, True), (3, 3, True)), "Minimum proficiency must be between 1 and 5."),
    ]
    for rows, message in cases:
        _, ctx = render(app, c, "/projects/new", "post", {**base_without_requirements(), **rows})
        assert ctx["errors"] == {"requirements": message}, (rows, ctx["errors"])
        assert ctx["requirements"], "never an empty list"

    # rows are re-rendered in index order (gaps allowed), empty rows included
    rows = {"req-7-skill_id": "4", "req-7-min_proficiency": "2",
            "req-0-skill_id": "3", "req-0-min_proficiency": "4", "req-0-is_mandatory": "1",
            "req-2-skill_id": "", "req-2-min_proficiency": "3",
            "req-9-skill_id": "3", "req-9-min_proficiency": "1"}
    _, ctx = render(app, c, "/projects/new", "post", {**base_without_requirements(), **rows})
    assert ctx["errors"] == {"requirements": "Each skill can only be listed once."}
    assert ctx["requirements"] == [
        {"skill_id": 3, "min_proficiency": 4, "is_mandatory": True},
        {"skill_id": None, "min_proficiency": 3, "is_mandatory": False},
        {"skill_id": 4, "min_proficiency": 2, "is_mandatory": False},
        {"skill_id": 3, "min_proficiency": 1, "is_mandatory": False}]
    # no requirement field at all -> one default row
    _, ctx = render(app, c, "/projects/new", "post", base_without_requirements())
    assert ctx["requirements"] == [{"skill_id": None, "min_proficiency": 3,
                                    "is_mandatory": True}]
    assert test_count() == 0


def test_new_success_student_project():
    c = owner()
    sponsor_id = dev_sql("SELECT sponsor_id FROM faculty WHERE faculty_id = 1")[0]["sponsor_id"]
    data = {**base_without_requirements(sponsor_id=str(sponsor_id), team_name="   ",
                                        description="  A test description.  "),
            "req-0-skill_id": "3", "req-0-min_proficiency": "3", "req-0-is_mandatory": "1",
            "req-2-skill_id": "", "req-2-min_proficiency": "5", "req-2-is_mandatory": "1",
            "req-7-skill_id": "4", "req-7-min_proficiency": "2"}
    pid = create_project(c, data)
    STATE["pid"] = pid
    STATE["sponsor"] = sponsor_id

    p = dev_sql("SELECT * FROM project WHERE project_id = %s", (pid,))[0]
    assert p["title"] == TITLE and p["status"] == "open" and p["project_type"] == "student"
    assert p["creator_id"] == OWNER and p["sponsor_id"] == sponsor_id
    assert p["description"] == "A test description."
    assert p["deadline"].isoformat() == data["deadline"]
    assert dev_sql("SELECT course_name FROM student_project WHERE project_id = %s",
                   (pid,))[0]["course_name"] == "CSC 3326"
    assert not dev_sql("SELECT 1 FROM startup_project WHERE project_id = %s", (pid,))
    reqs = dev_sql("SELECT skill_id, min_proficiency, is_mandatory FROM project_requirement "
                   "WHERE project_id = %s ORDER BY skill_id", (pid,))
    assert [(r["skill_id"], r["min_proficiency"], r["is_mandatory"]) for r in reqs] == \
        [(3, 3, 1), (4, 2, 0)]
    teams = dev_sql("SELECT team_no, team_name FROM team WHERE project_id = %s", (pid,))
    assert teams == [{"team_no": 1, "team_name": (TITLE + " Core Team")[:50]}]
    members = dev_sql("SELECT student_id, team_no, role, joined_at FROM membership "
                      "WHERE project_id = %s", (pid,))
    assert members == [{"student_id": OWNER, "team_no": 1, "role": "Project Lead",
                        "joined_at": date.today()}]

    notified = dev_sql("SELECT COUNT(*) AS n FROM notification WHERE type = 'match' "
                       "AND related_project_id = %s", (pid,))[0]["n"]
    found = flashes(c)
    if notified == 0:
        assert ("success", "Project created! No student matches the requirements yet.") in found
    elif notified == 1:
        assert ("success", "Project created! 1 matching student was notified.") in found
    else:
        assert ("success", f"Project created! {notified} matching students were notified.") \
            in found, found
    if trigger_exists("trg_requirement_match"):
        qualifying = dev_sql("SELECT COUNT(*) AS n FROM student AS s WHERE s.student_id <> %s "
                             "AND student_qualifies(s.student_id, %s)", (OWNER, pid))[0]["n"]
        assert notified == qualifying > 0, (notified, qualifying)
        assert not dev_sql("SELECT 1 FROM notification WHERE student_id = %s "
                           "AND related_project_id = %s", (OWNER, pid))


def test_new_success_startup_no_match():
    # two mandatory level-5 skills that no student holds together
    pair = dev_sql(
        "SELECT a.skill_id AS s1, b.skill_id AS s2 FROM skill a JOIN skill b "
        "ON a.skill_id < b.skill_id WHERE NOT EXISTS (SELECT 1 FROM student_skill x "
        "JOIN student_skill y ON y.student_id = x.student_id WHERE x.skill_id = a.skill_id "
        "AND y.skill_id = b.skill_id AND x.proficiency = 5 AND y.proficiency = 5) "
        "ORDER BY a.skill_id, b.skill_id LIMIT 1")[0]
    c = owner()
    data = {**base_without_requirements(project_type="startup", course_name="",
                                        company_name="TEST Ventures", description="",
                                        team_name="TEST Founders"),
            **req_rows((pair["s1"], 5, True), (pair["s2"], 5, True))}
    data["title"] = TEST_PREFIX + " Startup Without Matches"
    pid = create_project(c, data)
    STATE["pid_startup"] = pid
    assert_flash(c, "Project created! No student matches the requirements yet.", "success")
    p = dev_sql("SELECT description, sponsor_id, project_type FROM project "
                "WHERE project_id = %s", (pid,))[0]
    assert p == {"description": None, "sponsor_id": None, "project_type": "startup"}
    assert dev_sql("SELECT company_name FROM startup_project WHERE project_id = %s",
                   (pid,))[0]["company_name"] == "TEST Ventures"
    assert dev_sql("SELECT team_name FROM team WHERE project_id = %s",
                   (pid,))[0]["team_name"] == "TEST Founders"


def test_detail_as_owner():
    pid = STATE["pid"]
    _, ctx = render(app, owner(), f"/projects/{pid}")
    assert ctx["is_owner"] is True and ctx["is_member"] is True
    assert ctx["can_apply"] is False and ctx["apply_block_reason"] == "This is your project."
    assert ctx["project"]["course_name"] == "CSC 3326"
    assert ctx["project"]["sponsor_name"] == "Dr. Amara Okafor"
    assert ctx["project"]["sponsor_type"] == "faculty"
    member = ctx["teams"][0]["members"][0]
    assert member["student_id"] == OWNER and member["is_creator"] is True
    assert [r["skill_id"] for r in ctx["requirements"]] == [3, 4]


# --------------------------------------------------------------------------
# projects.edit
# --------------------------------------------------------------------------

def test_edit_get():
    pid = STATE["pid"]
    name, ctx = render(app, owner(), f"/projects/{pid}/edit")
    assert name == "projects/form.html"
    check_form_context(ctx, "edit")
    assert ctx["project"] == {"project_id": pid, "title": TITLE, "project_type": "student",
                              "status": "open"}
    form = ctx["form"]
    assert form["title"] == TITLE and form["course_name"] == "CSC 3326"
    assert form["company_name"] == "" and form["team_name"] == ""
    assert form["deadline"] == future()
    assert form["sponsor_id"] == str(STATE["sponsor"]) and form["status"] == "open"
    assert ctx["requirements"] == [{"skill_id": 3, "min_proficiency": 3, "is_mandatory": True},
                                   {"skill_id": 4, "min_proficiency": 2, "is_mandatory": False}]
    assert ctx["errors"] == {} and ctx["min_deadline"] is None


def test_edit_access():
    pid = STATE["pid"]
    message = error_message_of(app, client("student", OTHER_STUDENT), f"/projects/{pid}/edit")
    assert message == "Only the project owner can edit this project."
    assert client("student", OTHER_STUDENT).post(
        f"/projects/{pid}/edit", data=project_form(TEST_PREFIX + " hacked")).status_code == 403
    assert client("faculty", FACULTY).get(f"/projects/{pid}/edit").status_code == 403
    assert_redirect(client().get(f"/projects/{pid}/edit"), "/login")
    assert owner().get("/projects/999999/edit").status_code == 404
    # project 3 belongs to student 821
    assert owner().get("/projects/3/edit").status_code == 403
    assert dev_sql("SELECT title FROM project WHERE project_id = %s", (pid,))[0]["title"] == TITLE


def edit_form(**overrides):
    data = project_form(TITLE, status="open", sponsor_id=str(STATE["sponsor"]))
    data.update(overrides)
    return data


def test_edit_validation():
    pid = STATE["pid"]
    c = owner()
    url = f"/projects/{pid}/edit"
    _, ctx = render(app, c, url, "post", edit_form(status="archived"))
    assert ctx["errors"] == {"status": "Choose a valid status."}
    _, ctx = render(app, c, url, "post", edit_form(deadline=past()))
    assert ctx["errors"] == {"deadline": "An open project needs a deadline today or later."}
    _, ctx = render(app, c, url, "post", edit_form(deadline="2027-02-30"))
    assert ctx["errors"] == {"deadline": "Enter a valid deadline."}
    # project_type cannot change: a posted 'startup' is ignored, so the course
    # name is still required
    _, ctx = render(app, c, url, "post", edit_form(project_type="startup", course_name="",
                                                   company_name="Acme"))
    assert ctx["form"]["project_type"] == "student"
    assert set(ctx["errors"]) == {"course_name"}
    _, ctx = render(app, c, url, "post", {**base_without_requirements(status="open")})
    assert ctx["errors"] == {"requirements": "Add at least one required skill."}
    assert ctx["mode"] == "edit" and ctx["min_deadline"] is None
    assert ctx["project"]["title"] == TITLE and ctx["form"]["team_name"] == ""
    # nothing was saved
    assert dev_sql("SELECT COUNT(*) AS n FROM project_requirement WHERE project_id = %s",
                   (pid,))[0]["n"] == 2


def match_count(pid):
    return dev_sql("SELECT COUNT(*) AS n FROM notification WHERE type = 'match' "
                   "AND related_project_id = %s", (pid,))[0]["n"]


def assert_update_flash(c, added):
    if added <= 0:
        assert_flash(c, "Project updated.", "success")
    elif added == 1:
        assert_flash(c, "Project updated. 1 more matching student was notified.", "success")
    else:
        assert_flash(c, f"Project updated. {added} more matching students were notified.",
                     "success")


def test_edit_success_completed():
    pid = STATE["pid"]
    c = owner()
    before = match_count(pid)
    org = dev_sql("SELECT sponsor_id FROM organization ORDER BY org_name LIMIT 1")[0]["sponsor_id"]
    data = {**base_without_requirements(status="completed", deadline=past(10),
                                        description="", course_name="CSC 3326 Edited",
                                        sponsor_id=str(org), project_type="startup"),
            **req_rows((3, 2, True), (4, 3, False), (11, 1, False), start=3)}
    data["title"] = TITLE + " v2"
    resp = c.post(f"/projects/{pid}/edit", data=data)
    assert_redirect(resp, f"/projects/{pid}")
    # a completed project is never announced
    assert match_count(pid) == before
    assert_update_flash(c, 0)
    p = dev_sql("SELECT * FROM project WHERE project_id = %s", (pid,))[0]
    assert p["title"] == TITLE + " v2" and p["status"] == "completed"
    assert p["description"] is None and p["sponsor_id"] == org
    assert p["project_type"] == "student" and p["deadline"].isoformat() == past(10)
    assert dev_sql("SELECT course_name FROM student_project WHERE project_id = %s",
                   (pid,))[0]["course_name"] == "CSC 3326 Edited"
    reqs = dev_sql("SELECT skill_id, min_proficiency, is_mandatory FROM project_requirement "
                   "WHERE project_id = %s ORDER BY skill_id", (pid,))
    assert [(r["skill_id"], r["min_proficiency"], r["is_mandatory"]) for r in reqs] == \
        [(3, 2, 1), (4, 3, 0), (11, 1, 0)]


def test_edit_reopen_notifies():
    pid = STATE["pid"]
    c = owner()
    before = match_count(pid)
    data = {**base_without_requirements(status="open", deadline=future(20), sponsor_id=""),
            **req_rows((3, 2, True), (4, 3, False), (11, 1, False))}
    data["title"] = TITLE
    resp = c.post(f"/projects/{pid}/edit", data=data)
    assert_redirect(resp, f"/projects/{pid}")
    after = match_count(pid)
    added = after - before
    assert_update_flash(c, added)
    if trigger_exists("trg_project_reopened"):
        # level >= 2 instead of >= 3 on the mandatory skill: new students match
        assert added > 0
        qualifying = dev_sql("SELECT COUNT(*) AS n FROM student AS s WHERE s.student_id <> %s "
                             "AND student_qualifies(s.student_id, %s)", (OWNER, pid))[0]["n"]
        assert after == qualifying
    p = dev_sql("SELECT status, sponsor_id FROM project WHERE project_id = %s", (pid,))[0]
    assert p == {"status": "open", "sponsor_id": None}


# --------------------------------------------------------------------------
# projects.manage and owner actions
# --------------------------------------------------------------------------

def test_setup_applications():
    """Four qualifying students apply through applications.apply."""
    pid = STATE["pid"]
    applicants = students_with_skill(3, 3, exclude=[OWNER], limit=4)
    assert len(applicants) == 4
    STATE["applicants"] = applicants
    for sid, _ in applicants:
        c = client("student", sid)
        assert_redirect(c.post(f"/projects/{pid}/apply"), f"/projects/{pid}")
        assert_flash(c, "Application sent! The project owner has been notified.", "success")
    rows = dev_sql("SELECT student_id, status FROM application WHERE project_id = %s "
                   "ORDER BY student_id", (pid,))
    assert [(r["student_id"], r["status"]) for r in rows] == \
        [(sid, "pending") for sid, _ in applicants]


MANAGE_APP_SPEC = {"student_id": int, "name": str, "email": str, "status": str,
                   "applied_on": date, "match_score": (int, NONE), "qualifies": (bool, NONE),
                   "num_skills": int, "team_no": (int, NONE), "team_name": (str, NONE),
                   "role": (str, NONE)}
MANAGE_MEMBER_SPEC = {"student_id": int, "name": str, "email": str, "role": str,
                      "joined_at": date, "is_creator": bool}


def manage_ctx(c, pid, query=""):
    name, ctx = render(app, c, f"/projects/{pid}/manage{query}")
    assert name == "projects/manage.html"
    check_context(ctx, ["project", "applications", "filter", "application_counts", "teams",
                        "default_role"], "manage")
    check_dict(ctx["project"], {"project_id": int, "title": str, "status": str,
                                "project_type": str, "deadline": date, "subtype_label": str},
               "manage.project")
    check_list(ctx["applications"], MANAGE_APP_SPEC, "manage.applications")
    check_dict(ctx["application_counts"], APPLICATION_COUNTS_SPEC, "application_counts")
    for team in ctx["teams"]:
        check_dict(team, {"team_no": int, "team_name": str, "size": int, "members": list},
                   "team")
        check_list(team["members"], MANAGE_MEMBER_SPEC, "team.members")
    assert ctx["default_role"] == "Member"
    return ctx


def test_manage_get():
    pid = STATE["pid"]
    ctx = manage_ctx(owner(), pid)
    assert ctx["filter"] == "all"
    assert ctx["project"]["subtype_label"] == "CSC 3326"     # restored by the re-open edit
    assert ctx["application_counts"] == {"total": 4, "pending": 4, "accepted": 0, "rejected": 0}
    assert len(ctx["applications"]) == 4
    scores = [a["match_score"] for a in ctx["applications"]]
    assert scores == sorted(scores, reverse=True)
    assert all(a["team_no"] is None and a["qualifies"] is True for a in ctx["applications"])
    assert len(ctx["teams"]) == 1 and ctx["teams"][0]["members"][0]["student_id"] == OWNER
    assert ctx["teams"][0]["members"][0]["email"]
    ctx = manage_ctx(owner(), pid, "?status=accepted")
    assert ctx["filter"] == "accepted" and ctx["applications"] == []
    assert ctx["application_counts"]["total"] == 4
    assert manage_ctx(owner(), pid, "?status=weird")["filter"] == "all"


def test_manage_access():
    pid = STATE["pid"]
    message = error_message_of(app, client("student", OTHER_STUDENT), f"/projects/{pid}/manage")
    assert message == "Only the project owner can manage this project."
    assert client("faculty", FACULTY).get(f"/projects/{pid}/manage").status_code == 403
    assert_redirect(client().get(f"/projects/{pid}/manage"), "/login")
    assert owner().get("/projects/999999/manage").status_code == 404


def test_owner_actions_permissions():
    pid = STATE["pid"]
    sid = STATE["applicants"][0][0]
    urls = [f"/projects/{pid}/applications/{sid}/accept",
            f"/projects/{pid}/applications/{sid}/reject",
            f"/projects/{pid}/teams",
            f"/projects/{pid}/members/{sid}/remove"]
    other = client("student", OTHER_STUDENT)
    fac = client("faculty", FACULTY)
    for url in urls:
        msg = error_message_of(app, other, url, "post", {"team_no": "1", "team_name": "x"})
        assert msg == "Only the project owner can manage this project.", (url, msg)
        assert fac.post(url, data={"team_no": "1"}).status_code == 403
        assert_redirect(client().post(url), "/login")
    for url in [u.replace(f"/projects/{pid}/", "/projects/999999/") for u in urls]:
        assert owner().post(url, data={"team_no": "1", "team_name": "x"}).status_code == 404
    assert dev_sql("SELECT COUNT(*) AS n FROM application WHERE project_id = %s "
                   "AND status = 'pending'", (pid,))[0]["n"] == 4
    assert dev_sql("SELECT COUNT(*) AS n FROM team WHERE project_id = %s", (pid,))[0]["n"] == 1


def test_accept_validation():
    pid = STATE["pid"]
    sid = STATE["applicants"][0][0]
    c = owner()
    url = f"/projects/{pid}/applications/{sid}/accept"
    cases = [
        ({"team_no": "1", "role": "r" * 31}, "danger", "Role must be at most 30 characters."),
        ({"team_no": "new", "new_team_name": "  "}, "danger",
         "Enter a name for the new team (max 50 characters)."),
        ({"team_no": "new", "new_team_name": "n" * 51}, "danger",
         "Enter a name for the new team (max 50 characters)."),
        ({"team_no": "99"}, "danger", "Choose a team."),
        ({"team_no": "abc"}, "danger", "Choose a team."),
        ({}, "danger", "Choose a team."),
    ]
    for data, category, message in cases:
        resp = c.post(url, data=data)
        assert_redirect(resp, f"/projects/{pid}/manage")
        assert_flash(c, message, category)
    resp = c.post(f"/projects/{pid}/applications/{OTHER_STUDENT}/accept", data={"team_no": "1"})
    assert_redirect(resp, f"/projects/{pid}/manage")
    assert_flash(c, "This application is no longer pending.", "warning")
    assert dev_sql("SELECT status FROM application WHERE project_id = %s AND student_id = %s",
                   (pid, sid))[0]["status"] == "pending"
    assert dev_sql("SELECT COUNT(*) AS n FROM membership WHERE project_id = %s",
                   (pid,))[0]["n"] == 1


def test_accept_into_existing_team():
    pid = STATE["pid"]
    sid, name = STATE["applicants"][0]
    c = owner()
    resp = c.post(f"/projects/{pid}/applications/{sid}/accept",
                  data={"team_no": "1", "role": "  Developer  "})
    assert_redirect(resp, f"/projects/{pid}/manage")
    team_name = (TITLE + " Core Team")[:50]
    assert_flash(c, f"{name} was accepted into {team_name}.", "success")
    assert dev_sql("SELECT status FROM application WHERE project_id = %s AND student_id = %s",
                   (pid, sid))[0]["status"] == "accepted"
    assert dev_sql("SELECT team_no, role, joined_at FROM membership WHERE project_id = %s "
                   "AND student_id = %s", (pid, sid)) == [
        {"team_no": 1, "role": "Developer", "joined_at": date.today()}]
    if trigger_exists("trg_membership_created"):
        assert dev_sql("SELECT 1 FROM notification WHERE student_id = %s AND type = 'team' "
                       "AND related_project_id = %s", (sid, pid))
    # accepting twice is refused
    c.post(f"/projects/{pid}/applications/{sid}/accept", data={"team_no": "1"})
    assert_flash(c, "This application is no longer pending.", "warning")


def test_accept_into_new_team():
    pid = STATE["pid"]
    sid, name = STATE["applicants"][1]
    c = owner()
    resp = c.post(f"/projects/{pid}/applications/{sid}/accept",
                  data={"team_no": "new", "new_team_name": " TEST Squad B ", "role": ""})
    assert_redirect(resp, f"/projects/{pid}/manage")
    assert_flash(c, f"{name} was accepted into TEST Squad B.", "success")
    assert dev_sql("SELECT team_no, team_name FROM team WHERE project_id = %s ORDER BY team_no",
                   (pid,)) == [{"team_no": 1, "team_name": (TITLE + " Core Team")[:50]},
                               {"team_no": 2, "team_name": "TEST Squad B"}]
    assert dev_sql("SELECT team_no, role FROM membership WHERE project_id = %s "
                   "AND student_id = %s", (pid, sid)) == [{"team_no": 2, "role": "Member"}]


def test_reject():
    pid = STATE["pid"]
    sid, name = STATE["applicants"][2]
    c = owner()
    resp = c.post(f"/projects/{pid}/applications/{sid}/reject")
    assert_redirect(resp, f"/projects/{pid}/manage")
    assert_flash(c, f"The application from {name} was rejected.", "info")
    assert dev_sql("SELECT status FROM application WHERE project_id = %s AND student_id = %s",
                   (pid, sid))[0]["status"] == "rejected"
    c.post(f"/projects/{pid}/applications/{sid}/reject")
    assert_flash(c, "This application is no longer pending.", "warning")
    accepted = STATE["applicants"][0][0]
    c.post(f"/projects/{pid}/applications/{accepted}/reject")
    assert_flash(c, "This application is no longer pending.", "warning")
    assert dev_sql("SELECT status FROM application WHERE project_id = %s AND student_id = %s",
                   (pid, accepted))[0]["status"] == "accepted"


def test_create_team():
    pid = STATE["pid"]
    c = owner()
    url = f"/projects/{pid}/teams"
    for bad in ("", "   ", "d" * 51):
        resp = c.post(url, data={"team_name": bad})
        assert location(resp) == f"/projects/{pid}/manage#teams"
        assert_flash(c, "Team name is required (max 50 characters).", "danger")
    resp = c.post(url, data={"team_name": " TEST Design Squad "})
    assert location(resp) == f"/projects/{pid}/manage#teams"
    assert_flash(c, 'Team "TEST Design Squad" created.', "success")
    assert dev_sql("SELECT team_no, team_name FROM team WHERE project_id = %s "
                   "ORDER BY team_no DESC LIMIT 1", (pid,)) == [
        {"team_no": 3, "team_name": "TEST Design Squad"}]


def test_manage_after_decisions():
    pid = STATE["pid"]
    ctx = manage_ctx(owner(), pid)
    assert ctx["application_counts"] == {"total": 4, "pending": 1, "accepted": 2, "rejected": 1}
    statuses = [a["status"] for a in ctx["applications"]]
    assert statuses[0] == "pending" and statuses.count("pending") == 1
    accepted = {a["student_id"]: a for a in ctx["applications"] if a["status"] == "accepted"}
    first, second = STATE["applicants"][0][0], STATE["applicants"][1][0]
    assert accepted[first]["team_no"] == 1 and accepted[first]["role"] == "Developer"
    assert accepted[second]["team_name"] == "TEST Squad B"
    rejected = [a for a in ctx["applications"] if a["status"] == "rejected"][0]
    assert rejected["team_no"] is None and rejected["role"] is None
    teams = {t["team_no"]: t for t in ctx["teams"]}
    assert teams[1]["size"] == 2 and teams[2]["size"] == 1 and teams[3]["size"] == 0
    assert teams[1]["members"][0]["is_creator"] is True
    assert teams[3]["members"] == []
    ctx = manage_ctx(owner(), pid, "?status=pending")
    assert [a["student_id"] for a in ctx["applications"]] == [STATE["applicants"][3][0]]
    # the owner's dashboard counts this project
    _, dash = render(app, owner(), "/dashboard")
    mine = [p for p in dash["my_projects"] if p["project_id"] == pid][0]
    assert mine["pending_count"] == 1 and mine["member_count"] == 3 and mine["team_count"] == 3


def test_remove_member():
    pid = STATE["pid"]
    c = owner()
    resp = c.post(f"/projects/{pid}/members/{OWNER}/remove")
    assert location(resp) == f"/projects/{pid}/manage#teams"
    assert_flash(c, "You cannot remove yourself from your own project.", "danger")
    rejected = STATE["applicants"][2][0]
    c.post(f"/projects/{pid}/members/{rejected}/remove")
    assert_flash(c, "This student is not a member of the project.", "warning")

    sid, name = STATE["applicants"][0]
    resp = c.post(f"/projects/{pid}/members/{sid}/remove")
    assert location(resp) == f"/projects/{pid}/manage#teams"
    assert_flash(c, f"{name} was removed from the project.", "info")
    assert not dev_sql("SELECT 1 FROM membership WHERE project_id = %s AND student_id = %s",
                       (pid, sid))
    assert dev_sql("SELECT status FROM application WHERE project_id = %s AND student_id = %s",
                   (pid, sid))[0]["status"] == "rejected"
    if trigger_exists("trg_membership_removed"):
        assert not dev_sql("SELECT 1 FROM notification WHERE student_id = %s AND type = 'team' "
                           "AND related_project_id = %s", (sid, pid))
    assert dev_sql("SELECT 1 FROM membership WHERE project_id = %s AND student_id = %s",
                   (pid, OWNER))


def test_cleanup_leaves_nothing():
    """Delete the test projects now and check that nothing referencing them is left."""
    ids = [STATE.get("pid"), STATE.get("pid_startup")]
    cleanup_test_data()
    for pid in ids:
        if pid is None:
            continue
        left = dev_sql(
            "SELECT (SELECT COUNT(*) FROM project WHERE project_id = %(p)s) "
            "     + (SELECT COUNT(*) FROM student_project WHERE project_id = %(p)s) "
            "     + (SELECT COUNT(*) FROM startup_project WHERE project_id = %(p)s) "
            "     + (SELECT COUNT(*) FROM project_requirement WHERE project_id = %(p)s) "
            "     + (SELECT COUNT(*) FROM application WHERE project_id = %(p)s) "
            "     + (SELECT COUNT(*) FROM team WHERE project_id = %(p)s) "
            "     + (SELECT COUNT(*) FROM membership WHERE project_id = %(p)s) "
            "     + (SELECT COUNT(*) FROM notification WHERE related_project_id = %(p)s) AS n",
            {"p": pid})[0]["n"]
        assert left == 0, (pid, left)
    assert not dev_sql("SELECT 1 FROM notification WHERE content LIKE %s",
                       ('%"' + TEST_PREFIX + "%",))


TESTS = [
    test_new_get, test_new_access, test_new_field_errors, test_new_requirement_errors,
    test_new_success_student_project, test_new_success_startup_no_match, test_detail_as_owner,
    test_edit_get, test_edit_access, test_edit_validation, test_edit_success_completed,
    test_edit_reopen_notifies,
    test_setup_applications, test_manage_get, test_manage_access,
    test_owner_actions_permissions, test_accept_validation, test_accept_into_existing_team,
    test_accept_into_new_team, test_reject, test_create_team, test_manage_after_decisions,
    test_remove_member, test_cleanup_leaves_nothing,
]


def main():
    cleanup_test_data()        # leftovers of an interrupted run
    return run_tests("BE-2 projects (write paths)", TESTS, cleanup=cleanup_test_data)


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
