"""BE-1 tests of the students blueprint (contract section 8.3).

Run from the repository root:

    .venv/Scripts/python.exe tests/be1_students.py

POST actions run on a TEST student (test.be1.2@aui.ma) that is deleted at the
end (its skills, interests, endorsements and notifications cascade).
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))

from be1_common import (BOOL, DATE, INT, OPT_INT, OPT_STR, Checker, check_keys,  # noqa: E402
                        check_row_keys, cleanup_test_rows, create_test_student, dev_sql,
                        get_page, location, login_as, make_app, pop_flashes,
                        session_user)

ck = Checker("be1_students")
app = make_app()
STATE = {}

STUDENT_KEYS = {"student_id": INT, "first_name": str, "last_name": str, "email": str,
                "birth_date": DATE}
SKILL_KEYS = {"skill_id": INT, "skill_name": str, "category": str, "parent_skill_id": OPT_INT,
              "parent_skill_name": OPT_STR, "proficiency": INT, "endorsement_count": INT}
ENDORSEMENT_KEYS = {"faculty_id": INT, "faculty_name": str, "department": str, "skill_id": INT,
                    "skill_name": str, "endorsed_on": DATE}
OPTION_KEYS = {"skill_id": INT, "skill_name": str, "category": str, "parent_skill_name": OPT_STR}


def client_as(kind, user_id):
    client = app.test_client()
    login_as(client, kind, user_id)
    return client


def test_access_control():
    ck.section("access control")
    visitor = app.test_client()
    for method, url in (("get", "/profile"), ("get", "/students"), ("get", "/students/168"),
                        ("post", "/profile/info"), ("post", "/profile/skills"),
                        ("post", "/profile/skills/3/delete"), ("post", "/profile/interests"),
                        ("post", "/profile/interests/delete"), ("post", "/students/168/endorse")):
        resp = getattr(visitor, method)(url)
        ck.check(resp.status_code == 302 and location(resp).startswith("/login?next="),
                 f"visitor {method.upper()} {url} -> login", (resp.status_code, location(resp)))
    pop_flashes(visitor)

    faculty = client_as("faculty", 1)
    for method, url in (("get", "/profile"), ("post", "/profile/info"),
                        ("post", "/profile/skills"), ("post", "/profile/skills/3/delete"),
                        ("post", "/profile/interests"), ("post", "/profile/interests/delete")):
        resp = getattr(faculty, method)(url)
        ck.check(resp.status_code == 403, f"faculty {method.upper()} {url} -> 403",
                 resp.status_code)
    student = client_as("student", 168)
    resp = student.post("/students/1/endorse", data={"skill_id": "3"})
    ck.check(resp.status_code == 403, "student POST endorse -> 403", resp.status_code)
    resp = student.get("/profile/info")
    ck.check(resp.status_code == 405, "GET /profile/info -> 405")


def test_profile_get():
    ck.section("GET /profile (Leo Silva)")
    resp, tpl, ctx = get_page(app, client_as("student", 168), "/profile")
    ck.check(resp.status_code == 200 and tpl == "students/profile.html", "200 profile.html",
             (resp.status_code, tpl))
    check_keys(ck, ctx, {"student": dict, "skills": list, "interests": list,
                         "endorsements": list, "all_skills": list, "stats": dict}, "profile")
    check_row_keys(ck, ctx["student"], STUDENT_KEYS, "profile.student")
    ck.check(ctx["student"]["birth_date"] == date(2003, 8, 25), "Leo birth date")
    skills = ctx["skills"]
    ck.check(len(skills) == 7, "Leo has 7 skills", len(skills))
    for s in skills:
        check_row_keys(ck, s, SKILL_KEYS, "profile.skills[]")
    ck.check([(s["category"], s["skill_name"]) for s in skills] ==
             sorted((s["category"], s["skill_name"]) for s in skills),
             "skills ordered by category, name")
    sql = [s for s in skills if s["skill_name"] == "SQL Databases"]
    ck.check(sql and sql[0]["endorsement_count"] == 1 and sql[0]["proficiency"] == 2,
             "SQL Databases level 2 with 1 endorsement", sql)
    figma = [s for s in skills if s["skill_name"] == "Figma"]
    ck.check(figma and figma[0]["parent_skill_name"] == "UI/UX Design"
             and figma[0]["parent_skill_id"] == 10, "Figma is a sub-skill of UI/UX Design", figma)
    ck.check(all(isinstance(i, str) for i in ctx["interests"]), "interests are strings")
    ck.check(ctx["interests"] == sorted(ctx["interests"], key=str.lower), "interests A-Z",
             ctx["interests"])
    db_interests = dev_sql("SELECT interest FROM student_interest WHERE student_id = 168")
    ck.check(sorted(ctx["interests"]) == sorted(r["interest"] for r in db_interests),
             "interests match the database")
    ck.check(len(ctx["endorsements"]) == 1, "one endorsement")
    for e in ctx["endorsements"]:
        check_row_keys(ck, e, ENDORSEMENT_KEYS, "profile.endorsements[]")
    ck.check(ctx["endorsements"][0]["faculty_name"] == "Dr. Amara Okafor"
             and ctx["endorsements"][0]["skill_name"] == "SQL Databases", "endorsed by Amara")
    ck.check(len(ctx["all_skills"]) == 40, "40 skill options", len(ctx["all_skills"]))
    for o in ctx["all_skills"][:3]:
        check_row_keys(ck, o, OPTION_KEYS, "all_skills[]")
    from helpers import dev_sql as ordered_sql  # expected order from PostgreSQL (collation differs by OS)
    expected = [(r["category"], r["skill_name"])
                for r in ordered_sql("SELECT category, skill_name FROM skill ORDER BY category, skill_name")]
    ck.check([(o["category"], o["skill_name"]) for o in ctx["all_skills"]] == expected,
             "all_skills ordered by category, skill_name")
    stats = ctx["stats"]
    check_keys(ck, stats, {"created_projects": INT, "teams": INT, "applications": INT,
                           "endorsements": INT}, "profile.stats")
    db = dev_sql("SELECT (SELECT COUNT(*) FROM project WHERE creator_id = 168) AS created_projects, "
                 "(SELECT COUNT(*) FROM membership WHERE student_id = 168) AS teams, "
                 "(SELECT COUNT(*) FROM application WHERE student_id = 168) AS applications, "
                 "(SELECT COUNT(*) FROM endorsement WHERE student_id = 168) AS endorsements")[0]
    ck.check(stats == db, "stats match the database", (stats, db))


def test_update_info():
    ck.section("POST /profile/info")
    sid = STATE["sid"]
    client = client_as("student", sid)
    cases = [({"first_name": "", "last_name": "X", "birth_date": "2004-01-01"},
              "First name is required."),
             ({"first_name": "A" * 31, "last_name": "", "birth_date": "2004-01-01"},
              "First name must be at most 30 characters."),
             ({"first_name": "New", "last_name": "", "birth_date": "2004-01-01"},
              "Last name is required."),
             ({"first_name": "New", "last_name": "Name", "birth_date": "2020-01-01"},
              "Enter a valid birth date (you must be at least 15 years old).")]
    for data, message in cases:
        resp = client.post("/profile/info", data=data)
        ck.check(resp.status_code == 302 and location(resp) == "/profile#info",
                 "redirect /profile#info", location(resp))
        ck.check(pop_flashes(client) == [("danger", message)], f"flash {message}")
    row = dev_sql("SELECT first_name, last_name FROM student WHERE student_id = %s", (sid,))[0]
    ck.check(row == {"first_name": "Testa", "last_name": "Beone"}, "nothing saved on errors", row)

    resp = client.post("/profile/info", data={"first_name": " Tessa ", "last_name": "Bee",
                                              "birth_date": "2003-07-01", "email": "x@aui.ma"})
    ck.check(location(resp) == "/profile#info", "redirect after success")
    ck.check(pop_flashes(client) == [("success", "Your information was updated.")],
             "success flash")
    row = dev_sql("SELECT first_name, last_name, birth_date, email FROM student "
                  "WHERE student_id = %s", (sid,))[0]
    ck.check(row == {"first_name": "Tessa", "last_name": "Bee", "birth_date": date(2003, 7, 1),
                     "email": "test.be1.2@aui.ma"}, "info saved, email unchanged", row)
    user = session_user(client)
    ck.check(user["name"] == "Tessa Bee" and user["id"] == sid, "session name updated", user)


def match_count(sid):
    return dev_sql("SELECT COUNT(*) AS n FROM notification WHERE student_id = %s "
                   "AND type = 'match'", (sid,))[0]["n"]


def test_save_skill():
    ck.section("POST /profile/skills")
    sid = STATE["sid"]
    client = client_as("student", sid)
    for data, message in (({"skill_id": "9999", "proficiency": "3"}, "Choose a skill from the list."),
                          ({"skill_id": "", "proficiency": "3"}, "Choose a skill from the list."),
                          ({"skill_id": "abc", "proficiency": "3"}, "Choose a skill from the list."),
                          ({"skill_id": "4", "proficiency": "6"},
                           "Proficiency must be between 1 and 5."),
                          ({"skill_id": "4", "proficiency": "0"},
                           "Proficiency must be between 1 and 5."),
                          ({"skill_id": "4"}, "Proficiency must be between 1 and 5.")):
        resp = client.post("/profile/skills", data=data)
        ck.check(resp.status_code == 302 and location(resp) == "/profile#skills",
                 "redirect /profile#skills", location(resp))
        ck.check(pop_flashes(client) == [("danger", message)], f"flash {message}", data)
    ck.check(dev_sql("SELECT COUNT(*) AS n FROM student_skill WHERE student_id = %s",
                     (sid,))[0]["n"] == 0, "no skill saved by invalid posts")

    total_new = 0
    for skill_id, name, level, label in ((4, "Web Development", 5, "Expert"),
                                         (13, "JavaScript", 5, "Expert"),
                                         (3, "SQL Databases", 4, "Advanced"),
                                         (1, "Python Programming", 3, "Intermediate")):
        before = match_count(sid)
        resp = client.post("/profile/skills", data={"skill_id": str(skill_id),
                                                    "proficiency": str(level)})
        new = match_count(sid) - before
        total_new += new
        expected = f"Skill added: {name} ({label})."
        if new == 1:
            expected += " You now match 1 more open project."
        elif new > 1:
            expected += f" You now match {new} more open projects."
        ck.check(pop_flashes(client) == [("success", expected)], f"flash {expected}")
    ck.check(total_new > 0, "adding skills created match notifications", total_new)
    rows = dev_sql("SELECT n.related_project_id FROM notification AS n WHERE n.student_id = %s "
                   "AND n.type = 'match' AND NOT student_qualifies(%s, n.related_project_id)",
                   (sid, sid))
    ck.check(rows == [], "every match notification is for a project the student qualifies for")

    # lowering: update message, no new matches
    before = match_count(sid)
    client.post("/profile/skills", data={"skill_id": "1", "proficiency": "1"})
    ck.check(pop_flashes(client) ==
             [("success", "Skill updated: Python Programming is now Beginner.")],
             "update flash (lowered)")
    ck.check(match_count(sid) == before, "lowering creates no notification")
    level = dev_sql("SELECT proficiency FROM student_skill WHERE student_id = %s AND skill_id = 1",
                    (sid,))[0]["proficiency"]
    ck.check(level == 1, "level updated (upsert)", level)
    ck.check(dev_sql("SELECT COUNT(*) AS n FROM student_skill WHERE student_id = %s",
                     (sid,))[0]["n"] == 4, "upsert did not add a row")

    # raising a level can add matches: message checked against the database
    before = match_count(sid)
    client.post("/profile/skills", data={"skill_id": "1", "proficiency": "5"})
    new = match_count(sid) - before
    expected = "Skill updated: Python Programming is now Expert."
    if new:
        expected += f" You now match {new} more open project{'' if new == 1 else 's'}."
    ck.check(pop_flashes(client) == [("success", expected)], f"flash {expected}")


def test_interests():
    ck.section("POST /profile/interests and /profile/interests/delete")
    sid = STATE["sid"]
    client = client_as("student", sid)
    for value in ("", "   ", "x" * 51):
        resp = client.post("/profile/interests", data={"interest": value})
        ck.check(location(resp) == "/profile#interests", "redirect /profile#interests")
        ck.check(pop_flashes(client) == [("danger", "An interest must be 1 to 50 characters long.")],
                 f"length error for {len(value)} chars")
    client.post("/profile/interests", data={"interest": "  Robotics "})
    ck.check(pop_flashes(client) == [("success", "Interest added: Robotics.")], "added flash")
    client.post("/profile/interests", data={"interest": "x" * 50})
    ck.check(pop_flashes(client) == [("success", f"Interest added: {'x' * 50}.")], "50 chars ok")
    client.post("/profile/interests", data={"interest": "robotics"})
    ck.check(pop_flashes(client) == [("warning", "You already listed this interest.")],
             "case-insensitive duplicate")
    client.post("/profile/interests", data={"interest": "Art"})
    pop_flashes(client)
    resp, tpl, ctx = get_page(app, client, "/profile")
    ck.check(ctx["interests"] == ["Art", "Robotics", "x" * 50], "interests A-Z",
             ctx["interests"])

    resp = client.post("/profile/interests/delete", data={"interest": "Robotics"})
    ck.check(location(resp) == "/profile#interests", "delete redirect")
    ck.check(pop_flashes(client) == [("info", "Interest removed.")], "removed flash")
    for value in ("Robotics", "", "Never listed"):
        client.post("/profile/interests/delete", data={"interest": value})
        ck.check(pop_flashes(client) == [("warning", "This interest is not in your profile.")],
                 f"not found flash for {value!r}")
    # another student's interest cannot be removed
    leo_interest = dev_sql("SELECT interest FROM student_interest WHERE student_id = 168 "
                           "ORDER BY interest LIMIT 1")
    if leo_interest:
        client.post("/profile/interests/delete", data={"interest": leo_interest[0]["interest"]})
        pop_flashes(client)
        ck.check(dev_sql("SELECT COUNT(*) AS n FROM student_interest WHERE student_id = 168 "
                         "AND interest = %s", (leo_interest[0]["interest"],))[0]["n"] == 1,
                 "Leo's interest untouched")


def test_directory():
    ck.section("GET /students")
    client = client_as("student", 168)
    resp, tpl, ctx = get_page(app, client, "/students")
    ck.check(resp.status_code == 200 and tpl == "students/directory.html", "200 directory.html")
    check_keys(ck, ctx, {"students": list, "filters": dict, "selected_skill": type(None),
                         "all_skills": list, "pagination": dict, "params": dict}, "directory")
    ck.check(ctx["filters"] == {"q": "", "skill_id": None, "min_proficiency": 1}, "default filters",
             ctx["filters"])
    ck.check(ctx["params"] == {}, "no params")
    total = dev_sql("SELECT COUNT(*) AS n FROM student")[0]["n"]
    ck.check(ctx["pagination"]["total"] == total and ctx["pagination"]["per_page"] == 20,
             "all students, 20 per page", ctx["pagination"])
    ck.check(len(ctx["students"]) == 20, "20 rows on page 1")
    row_keys = {"student_id": INT, "first_name": str, "last_name": str, "name": str, "email": str,
                "num_skills": INT, "endorsement_count": INT, "top_skills": list,
                "matched_proficiency": type(None)}
    for s in ctx["students"]:
        check_row_keys(ck, s, row_keys, "directory.students[]")
        ck.check(len(s["top_skills"]) <= 3 and s["name"] == f"{s['first_name']} {s['last_name']}",
                 "top skills <= 3, name")
        tops = s["top_skills"]
        ck.check(all(set(t) == {"skill_name", "proficiency"} and isinstance(t["proficiency"], int)
                     for t in tops), "top skill keys")
        ck.check(tops == sorted(tops, key=lambda t: (-t["proficiency"], t["skill_name"])),
                 "top skills by proficiency DESC, name", tops)
    keys = [(s["last_name"], s["first_name"]) for s in ctx["students"]]
    ck.check(keys == sorted(keys, key=lambda k: (k[0].lower(), k[1].lower())) or keys == sorted(keys),
             "ordered by last_name, first_name", keys[:5])

    # Leo's row
    resp, tpl, ctx = get_page(app, client, "/students?q=silva")
    names = [s["name"] for s in ctx["students"]]
    ck.check("Leo Silva" in names, "q=silva finds Leo")
    ck.check(all("silva" in (s["name"] + s["email"]).lower() for s in ctx["students"]),
             "every result contains silva")
    db_n = dev_sql("SELECT COUNT(*) AS n FROM student WHERE first_name || ' ' || last_name "
                   "ILIKE '%%silva%%' OR email ILIKE '%%silva%%'")[0]["n"]
    ck.check(ctx["pagination"]["total"] == db_n, "count matches the database")
    ck.check(ctx["params"] == {"q": "silva"}, "params q", ctx["params"])
    leo = [s for s in ctx["students"] if s["student_id"] == 168][0]
    ck.check(leo["num_skills"] == 7 and leo["endorsement_count"] == 1, "Leo counts", leo)
    ck.check(leo["top_skills"][0] == {"skill_name": "Product Management", "proficiency": 4},
             "Leo top skill", leo["top_skills"])

    resp, tpl, ctx = get_page(app, client, "/students?q=Leo+Silva")
    ck.check([s["student_id"] for s in ctx["students"]] == [168], "full name search")
    resp, tpl, ctx = get_page(app, client, "/students?q=leo.silva@aui")
    ck.check([s["student_id"] for s in ctx["students"]] == [168], "email search")
    for q in ("%", "_", "'; DROP TABLE student; --", "\\"):
        resp, tpl, ctx = get_page(app, client, "/students?q=" + q.replace("%", "%25"))
        ck.check(resp.status_code == 200 and ctx["pagination"]["total"] == 0,
                 f"special search {q!r} is literal", ctx and ctx["pagination"]["total"])

    # skill filter (FR-9 acceptance)
    resp, tpl, ctx = get_page(app, client_as("faculty", 1),
                              "/students?skill_id=3&min_proficiency=4")
    ck.check(resp.status_code == 200, "faculty can search")
    ck.check(ctx["selected_skill"] == {"skill_id": 3, "skill_name": "SQL Databases"},
             "selected_skill", ctx["selected_skill"])
    ck.check(ctx["filters"] == {"q": "", "skill_id": 3, "min_proficiency": 4}, "filters")
    ck.check(ctx["params"] == {"skill_id": 3, "min_proficiency": 4}, "params", ctx["params"])
    db_n = dev_sql("SELECT COUNT(*) AS n FROM student_skill WHERE skill_id = 3 "
                   "AND proficiency >= 4")[0]["n"]
    ck.check(ctx["pagination"]["total"] == db_n, "count = students with SQL >= 4",
             (ctx["pagination"]["total"], db_n))
    levels = [s["matched_proficiency"] for s in ctx["students"]]
    ck.check(all(isinstance(v, int) and v >= 4 for v in levels), "matched levels >= 4", levels)
    ck.check(levels == sorted(levels, reverse=True), "ordered by matched_proficiency DESC")
    ck.check(levels[0] == 5, "best first")

    last_page = ctx["pagination"]["pages"]
    resp, tpl, ctx = get_page(app, client, f"/students?skill_id=3&min_proficiency=4&page={last_page}")
    ck.check(ctx["pagination"]["page"] == last_page and ctx["students"]
             and ctx["students"][-1]["matched_proficiency"] == 4, "last page has level 4")
    resp, tpl, ctx = get_page(app, client, "/students?skill_id=3&page=999")
    ck.check(ctx["pagination"]["page"] == ctx["pagination"]["pages"], "page clamped")
    ck.check(ctx["params"] == {"skill_id": 3}, "min_proficiency 1 not in params", ctx["params"])
    resp, tpl, ctx = get_page(app, client, "/students?skill_id=9999&min_proficiency=9&page=x")
    ck.check(ctx["filters"] == {"q": "", "skill_id": None, "min_proficiency": 1}
             and ctx["selected_skill"] is None and ctx["pagination"]["page"] == 1,
             "invalid filters ignored", ctx["filters"])
    resp, tpl, ctx = get_page(app, client, "/students?q=silva&skill_id=40&min_proficiency=4")
    ck.check([s["student_id"] for s in ctx["students"]] == [168]
             and ctx["students"][0]["matched_proficiency"] == 4, "name + skill filters combined",
             [s["student_id"] for s in ctx["students"]])


def test_view():
    ck.section("GET /students/<id>")
    resp, tpl, ctx = get_page(app, client_as("faculty", 1), "/students/168")
    ck.check(resp.status_code == 200 and tpl == "students/view.html", "200 view.html")
    check_keys(ck, ctx, {"student": dict, "skills": list, "interests": list, "endorsements": list,
                         "created_projects": list, "memberships": list, "is_self": BOOL,
                         "can_endorse": BOOL, "endorsable_skills": list}, "view")
    check_row_keys(ck, ctx["student"], STUDENT_KEYS, "view.student")
    for s in ctx["skills"]:
        check_row_keys(ck, s, dict(SKILL_KEYS, endorsed_by_me=BOOL), "view.skills[]")
    by_name = {s["skill_name"]: s for s in ctx["skills"]}
    ck.check(by_name["SQL Databases"]["endorsed_by_me"] is True, "endorsed_by_me for SQL")
    ck.check(sum(s["endorsed_by_me"] for s in ctx["skills"]) == 1, "only one endorsed by me")
    ck.check(ctx["is_self"] is False and ctx["can_endorse"] is True, "faculty: can endorse")
    endorsable = ctx["endorsable_skills"]
    ck.check(len(endorsable) == 6 and 3 not in [e["skill_id"] for e in endorsable],
             "endorsable = claimed skills not yet endorsed by me", endorsable)
    for e in endorsable:
        check_row_keys(ck, e, {"skill_id": INT, "skill_name": str, "proficiency": INT},
                       "endorsable_skills[]")
    ck.check([e["skill_name"] for e in endorsable] == sorted(e["skill_name"] for e in endorsable),
             "endorsable skills by name")
    for m in ctx["memberships"]:
        check_row_keys(ck, m, {"project_id": INT, "title": str, "project_status": str,
                               "team_no": INT, "team_name": str, "role": str, "joined_at": DATE},
                       "memberships[]")
    db_m = dev_sql("SELECT COUNT(*) AS n FROM membership WHERE student_id = 168")[0]["n"]
    ck.check(len(ctx["memberships"]) == db_m, "all memberships")
    dates = [m["joined_at"] for m in ctx["memberships"]]
    ck.check(dates == sorted(dates, reverse=True), "memberships by joined_at DESC")

    resp, tpl, ctx = get_page(app, client_as("faculty", 2), "/students/168")
    ck.check(all(s["endorsed_by_me"] is False for s in ctx["skills"])
             and len(ctx["endorsable_skills"]) == 7, "other faculty: all 7 endorsable")

    resp, tpl, ctx = get_page(app, client_as("student", 168), "/students/168")
    ck.check(ctx["is_self"] is True and ctx["can_endorse"] is False
             and ctx["endorsable_skills"] == [], "own public profile")
    ck.check(all(s["endorsed_by_me"] is False for s in ctx["skills"]), "student: endorsed_by_me False")

    resp, tpl, ctx = get_page(app, client_as("student", 168), "/students/821")
    ck.check(ctx["is_self"] is False and ctx["can_endorse"] is False, "other student's profile")
    ck.check(any(p["project_id"] == 3 for p in ctx["created_projects"]), "821 created project 3")
    for p in ctx["created_projects"]:
        check_row_keys(ck, p, {"project_id": INT, "title": str, "status": str,
                               "project_type": str, "deadline": DATE}, "created_projects[]")
    ids = [p["project_id"] for p in ctx["created_projects"]]
    ck.check(ids == sorted(ids, reverse=True), "created projects by id DESC")

    resp = client_as("student", 168).get("/students/99999999")
    ck.check(resp.status_code == 404, "unknown student -> 404", resp.status_code)


def test_endorse_and_delete_skill():
    ck.section("POST /students/<id>/endorse and /profile/skills/<id>/delete")
    sid = STATE["sid"]
    faculty = client_as("faculty", 1)
    url = f"/students/{sid}/endorse"
    target = f"/students/{sid}#skills"

    resp = faculty.post(url, data={"skill_id": "38"})      # Excel, not claimed
    ck.check(resp.status_code == 302 and location(resp) == target, "redirect to profile#skills",
             location(resp))
    ck.check(pop_flashes(faculty) == [("danger", "This student has not listed that skill.")],
             "unclaimed skill refused")
    faculty.post(url, data={"skill_id": "junk"})
    ck.check(pop_flashes(faculty) == [("danger", "This student has not listed that skill.")],
             "invalid skill id refused")

    notif_before = dev_sql("SELECT COUNT(*) AS n FROM notification WHERE student_id = %s",
                           (sid,))[0]["n"]
    faculty.post(url, data={"skill_id": "4"})
    ck.check(pop_flashes(faculty) == [("success", "You endorsed Tessa Bee's Web Development "
                                                  "skill.")], "endorse flash")
    row = dev_sql("SELECT endorsed_on FROM endorsement WHERE faculty_id = 1 AND student_id = %s "
                  "AND skill_id = 4", (sid,))
    ck.check(len(row) == 1 and row[0]["endorsed_on"] == date.today(), "endorsement row today")
    notif = dev_sql("SELECT type, content FROM notification WHERE student_id = %s "
                    "ORDER BY notif_no DESC LIMIT 1", (sid,))[0]
    ck.check(notif == {"type": "system",
                       "content": "Dr. Amara Okafor endorsed your Web Development skill."},
             "student notified by the trigger", notif)
    ck.check(dev_sql("SELECT COUNT(*) AS n FROM notification WHERE student_id = %s", (sid,))[0]["n"]
             == notif_before + 1, "exactly one notification")

    faculty.post(url, data={"skill_id": "4"})
    ck.check(pop_flashes(faculty) == [("warning", "You have already endorsed this skill.")],
             "second endorsement refused")
    resp = faculty.post("/students/99999999/endorse", data={"skill_id": "4"})
    ck.check(resp.status_code == 404, "unknown student -> 404")

    other = client_as("faculty", 2)
    other.post(url, data={"skill_id": "4"})
    pop_flashes(other)
    resp, tpl, ctx = get_page(app, client_as("student", sid), "/profile")
    web = [s for s in ctx["skills"] if s["skill_id"] == 4][0]
    ck.check(web["endorsement_count"] == 2, "endorsement_count 2", web)
    ck.check(len(ctx["endorsements"]) == 2 and ctx["stats"]["endorsements"] == 2,
             "endorsements listed on the profile")

    student = client_as("student", sid)
    resp = student.post("/profile/skills/4/delete")
    ck.check(resp.status_code == 302 and location(resp) == "/profile#skills", "delete redirect")
    ck.check(pop_flashes(student) == [("info", "Skill removed: Web Development.")], "removed flash")
    ck.check(dev_sql("SELECT COUNT(*) AS n FROM endorsement WHERE student_id = %s AND skill_id = 4",
                     (sid,))[0]["n"] == 0, "endorsements of the skill removed")
    ck.check(dev_sql("SELECT COUNT(*) AS n FROM student_skill WHERE student_id = %s AND skill_id = 4",
                     (sid,))[0]["n"] == 0, "skill removed")
    student.post("/profile/skills/4/delete")
    ck.check(pop_flashes(student) == [("warning", "This skill is not in your profile.")],
             "second delete -> warning")
    student.post("/profile/skills/9999/delete")
    ck.check(pop_flashes(student) == [("warning", "This skill is not in your profile.")],
             "unknown skill -> warning")
    # Leo's skill 3 cannot be removed by the test student (only own rows)
    student.post("/profile/skills/3/delete")
    pop_flashes(student)
    ck.check(dev_sql("SELECT COUNT(*) AS n FROM student_skill WHERE student_id = 168 "
                     "AND skill_id = 3")[0]["n"] == 1, "other students' skills untouched")


def main():
    cleanup_test_rows()
    STATE["sid"] = create_test_student(2)
    try:
        for test in (test_access_control, test_profile_get, test_update_info, test_save_skill,
                     test_interests, test_directory, test_view, test_endorse_and_delete_skill):
            ck.run(test)
    finally:
        cleanup_test_rows()
    left = dev_sql("SELECT COUNT(*) AS n FROM student WHERE email LIKE 'test.be1.%%'")[0]["n"]
    ck.check(left == 0, "test student removed")
    return ck.summary()


if __name__ == "__main__":
    sys.exit(main())
