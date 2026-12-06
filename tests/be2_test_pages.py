"""BE-2 read-only pages: landing, dashboards, project list/detail, my
applications, insights. Nothing is written to the database.

Run from the repository root:
    .venv/Scripts/python.exe tests/be2_test_pages.py
"""
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from be2_support import (APPLICATION_COUNTS_SPEC, CARD_SPEC, NONE, NUMBER,  # noqa: E402
                         PAGINATION_SPEC, SKILL_OPTION_SPEC, assert_redirect, check_context,
                         check_dict, check_list, dev_sql, login_as, make_app, make_test_app,
                         render, run_tests)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
app = make_test_app()


def client(kind=None, user_id=None):
    c = app.test_client()
    if kind:
        login_as(c, kind, user_id)
    return c


# --------------------------------------------------------------------------
# main.index
# --------------------------------------------------------------------------

def test_index_visitor():
    name, ctx = render(app, client(), "/")
    assert name == "index.html"
    check_context(ctx, ["stats", "featured", "top_skills"], "index")
    check_dict(ctx["stats"], {k: int for k in ("students", "faculty", "organizations", "projects",
                                               "open_projects", "skills", "applications",
                                               "teams")}, "index.stats")
    db = dev_sql("SELECT (SELECT COUNT(*) FROM student) AS students, "
                 "(SELECT COUNT(*) FROM skill) AS skills, "
                 "(SELECT COUNT(*) FROM faculty) AS faculty")[0]
    assert ctx["stats"]["students"] == db["students"]
    assert ctx["stats"]["skills"] == db["skills"]
    assert ctx["stats"]["faculty"] == db["faculty"]

    featured = ctx["featured"]
    assert 1 <= len(featured) <= 6
    check_list(featured, CARD_SPEC, "featured")
    for p in featured:
        assert p["status"] == "open" and p["deadline"] >= date.today()
        assert p["match_score"] is None and p["qualifies"] is None
    counts = [p["num_applications"] for p in featured]
    assert counts == sorted(counts, reverse=True), counts

    top = ctx["top_skills"]
    assert len(top) == 8
    check_list(top, {"skill_id": int, "skill_name": str, "category": str,
                     "num_students": int}, "top_skills")
    nums = [s["num_students"] for s in top]
    assert nums == sorted(nums, reverse=True)
    best = dev_sql("SELECT skill_id, COUNT(*) AS n FROM student_skill "
                   "GROUP BY skill_id ORDER BY n DESC LIMIT 1")[0]
    assert top[0]["num_students"] == best["n"]


def test_index_signed_in_redirects():
    for kind, uid in (("student", 168), ("faculty", 1)):
        resp = client(kind, uid).get("/")
        assert_redirect(resp, "/dashboard")


# --------------------------------------------------------------------------
# main.dashboard
# --------------------------------------------------------------------------

def test_dashboard_visitor_redirects_to_login():
    resp = client().get("/dashboard")
    assert_redirect(resp, "/login?next=/dashboard")


def test_dashboard_student():
    name, ctx = render(app, client("student", 168), "/dashboard")
    assert name == "dashboard.html"
    check_context(ctx, ["student", "stats", "recommended", "recent_notifications",
                        "my_projects", "my_teams"], "dashboard")
    check_dict(ctx["student"], {"student_id": int, "first_name": str, "last_name": str,
                                "email": str, "birth_date": date}, "student")
    assert ctx["student"]["student_id"] == 168
    check_dict(ctx["stats"], {k: int for k in ("unread_notifications", "pending_applications",
                                               "accepted_applications", "my_projects",
                                               "my_teams", "skills", "endorsements")}, "stats")
    assert ctx["stats"]["skills"] == dev_sql(
        "SELECT COUNT(*) AS n FROM student_skill WHERE student_id = 168")[0]["n"]

    rec = ctx["recommended"]
    assert len(rec) <= 6
    check_list(rec, CARD_SPEC, "recommended")
    for p in rec:
        assert p["status"] == "open" and p["deadline"] >= date.today()
        assert p["creator_id"] != 168 and p["match_score"] > 0
        assert isinstance(p["qualifies"], bool)
        taken = dev_sql("SELECT EXISTS (SELECT 1 FROM membership WHERE project_id = %(p)s "
                        "AND student_id = 168) OR EXISTS (SELECT 1 FROM application "
                        "WHERE project_id = %(p)s AND student_id = 168) AS taken",
                        {"p": p["project_id"]})[0]["taken"]
        assert not taken, p["project_id"]
    keys = [(not p["qualifies"], -p["match_score"], p["deadline"]) for p in rec]
    assert keys == sorted(keys), "recommended order"

    notes = ctx["recent_notifications"]
    assert len(notes) <= 5
    check_list(notes, {"notif_no": int, "type": str, "content": (str, NONE), "is_read": bool,
                       "created_at": date, "related_project_id": (int, NONE),
                       "project_title": (str, NONE)}, "recent_notifications")
    for n in notes:
        assert (n["project_title"] is None) == (n["related_project_id"] is None)

    check_list(ctx["my_projects"], {"project_id": int, "title": str, "status": str,
                                    "project_type": str, "deadline": date,
                                    "pending_count": int, "member_count": int,
                                    "team_count": int, "notified_count": int}, "my_projects")
    check_list(ctx["my_teams"], {"project_id": int, "title": str, "project_status": str,
                                 "team_no": int, "team_name": str, "role": str,
                                 "joined_at": date, "is_owner": bool}, "my_teams")
    assert len(ctx["my_teams"]) == ctx["stats"]["my_teams"]
    joined = [t["joined_at"] for t in ctx["my_teams"]]
    assert joined == sorted(joined, reverse=True)


def test_dashboard_project_owner():
    # student 821 created project 3
    _, ctx = render(app, client("student", 821), "/dashboard")
    mine = {p["project_id"]: p for p in ctx["my_projects"]}
    assert 3 in mine
    p3 = mine[3]
    db = dev_sql("SELECT (SELECT COUNT(*) FROM membership WHERE project_id = 3) AS members, "
                 "(SELECT COUNT(*) FROM notification WHERE type = 'match' "
                 " AND related_project_id = 3) AS notified")[0]
    assert p3["member_count"] == db["members"] and p3["notified_count"] == db["notified"]
    assert any(t["project_id"] == 3 and t["is_owner"] for t in ctx["my_teams"])


def test_dashboard_faculty():
    name, ctx = render(app, client("faculty", 1), "/dashboard")
    assert name == "dashboard_faculty.html"
    check_context(ctx, ["faculty", "stats", "recent_endorsements", "sponsored_projects"],
                  "faculty dashboard")
    check_dict(ctx["faculty"], {"faculty_id": int, "sponsor_id": int, "faculty_name": str,
                                "department": str, "email": str}, "faculty")
    assert ctx["faculty"]["faculty_name"] == "Dr. Amara Okafor"
    check_dict(ctx["stats"], {k: int for k in ("endorsements_given", "students_endorsed",
                                               "sponsored_projects",
                                               "open_sponsored_projects")}, "stats")
    check_list(ctx["recent_endorsements"], {"student_id": int, "student_name": str,
                                            "skill_id": int, "skill_name": str,
                                            "endorsed_on": date}, "recent_endorsements")
    assert len(ctx["recent_endorsements"]) <= 10
    assert any(e["student_id"] == 168 and e["skill_id"] == 3
               for e in ctx["recent_endorsements"])
    check_list(ctx["sponsored_projects"], {"project_id": int, "title": str, "status": str,
                                           "project_type": str, "deadline": date,
                                           "creator_id": int, "creator_name": str,
                                           "member_count": int, "num_applications": int},
               "sponsored_projects")
    assert len(ctx["sponsored_projects"]) == ctx["stats"]["sponsored_projects"]
    assert any(p["project_id"] == 3 for p in ctx["sponsored_projects"])
    deadlines = [p["deadline"] for p in ctx["sponsored_projects"]]
    assert deadlines == sorted(deadlines, reverse=True)


# --------------------------------------------------------------------------
# projects.list
# --------------------------------------------------------------------------

LIST_KEYS = ["projects", "filters", "all_skills", "is_student", "pagination", "params"]


def test_list_default_visitor():
    name, ctx = render(app, client(), "/projects")
    assert name == "projects/list.html"
    check_context(ctx, LIST_KEYS, "list")
    check_dict(ctx["filters"], {"q": str, "skill_id": (int, NONE), "project_type": str,
                                "status": str, "matching": bool, "sort": str}, "filters")
    assert ctx["filters"] == {"q": "", "skill_id": None, "project_type": "", "status": "open",
                              "matching": False, "sort": "newest"}
    assert ctx["params"] == {"status": "open"}
    assert ctx["is_student"] is False
    check_dict(ctx["pagination"], PAGINATION_SPEC, "pagination")
    open_count = dev_sql("SELECT COUNT(*) AS n FROM project WHERE status = 'open'")[0]["n"]
    assert ctx["pagination"]["total"] == open_count
    assert len(ctx["projects"]) == min(12, open_count)
    check_list(ctx["projects"], CARD_SPEC, "projects")
    ids = [p["project_id"] for p in ctx["projects"]]
    assert ids == sorted(ids, reverse=True)
    assert all(p["status"] == "open" and p["match_score"] is None for p in ctx["projects"])
    check_list(ctx["all_skills"], SKILL_OPTION_SPEC, "all_skills")
    assert len(ctx["all_skills"]) == dev_sql("SELECT COUNT(*) AS n FROM skill")[0]["n"]
    order = [(s["category"], s["skill_name"]) for s in ctx["all_skills"]]
    # expected order from PostgreSQL itself (its text collation differs between systems)
    assert order == [(r["category"], r["skill_name"]) for r in
                     dev_sql("SELECT category, skill_name FROM skill ORDER BY category, skill_name")]


def test_list_card_project_3():
    _, ctx = render(app, client(), "/projects?q=CarbonMate")
    p = [x for x in ctx["projects"] if x["project_id"] == 3][0]
    assert p["title"] == "CarbonMate AI" and p["creator_id"] == 821
    assert p["subtype_label"] == "TerraMesh Technologies"
    assert p["sponsor_name"] == "Dr. Amara Okafor" and p["sponsor_type"] == "faculty"
    # mandatory first, then by name
    assert p["required_skills"] == ["Project Management", "Public Speaking",
                                    "Business Analysis"], p["required_skills"]
    n = dev_sql("SELECT COUNT(*) AS n FROM application WHERE project_id = 3")[0]["n"]
    assert p["num_applications"] == n


def test_list_filters():
    c = client()
    _, ctx = render(app, c, "/projects?status=all&project_type=startup&skill_id=3&q=a&page=1")
    assert ctx["filters"]["status"] == "all" and ctx["filters"]["project_type"] == "startup"
    assert ctx["params"] == {"q": "a", "skill_id": 3, "project_type": "startup",
                             "status": "all"}
    expected = dev_sql(
        "SELECT COUNT(*) AS n FROM project AS p WHERE p.project_type = 'startup' "
        "AND (p.title ILIKE '%%a%%' OR p.description ILIKE '%%a%%') "
        "AND EXISTS (SELECT 1 FROM project_requirement r WHERE r.project_id = p.project_id "
        "AND r.skill_id = 3)")[0]["n"]
    assert ctx["pagination"]["total"] == expected
    for p in ctx["projects"]:
        assert p["project_type"] == "startup"
        assert "SQL Databases" in p["required_skills"]

    _, ctx = render(app, c, "/projects?status=in_progress&sort=deadline")
    assert all(p["status"] == "in_progress" for p in ctx["projects"])
    deadlines = [p["deadline"] for p in ctx["projects"]]
    assert deadlines == sorted(deadlines)
    assert ctx["params"] == {"status": "in_progress", "sort": "deadline"}

    # invalid values fall back to the defaults
    _, ctx = render(app, c, "/projects?status=bogus&project_type=x&sort=evil&skill_id=abc")
    assert ctx["filters"]["status"] == "open" and ctx["filters"]["project_type"] == ""
    assert ctx["filters"]["sort"] == "newest" and ctx["filters"]["skill_id"] is None

    # visitors cannot use the student-only options
    _, ctx = render(app, c, "/projects?sort=match&matching=1")
    assert ctx["filters"]["sort"] == "newest" and ctx["filters"]["matching"] is False
    assert "matching" not in ctx["params"] and "sort" not in ctx["params"]


def test_list_search_is_parameterized():
    c = client()
    _, ctx = render(app, c, "/projects?q=%27%3B+DROP+TABLE+project%3B+--&status=all")
    assert ctx["pagination"]["total"] == 0
    assert dev_sql("SELECT COUNT(*) AS n FROM project")[0]["n"] > 0
    # % and _ typed by the user are literal characters
    _, ctx = render(app, c, "/projects?q=%25&status=all")
    assert ctx["pagination"]["total"] == dev_sql(
        "SELECT COUNT(*) AS n FROM project WHERE title LIKE '%%\\%%%%' "
        "OR description LIKE '%%\\%%%%'")[0]["n"]


def test_list_pagination():
    c = client()
    _, ctx = render(app, c, "/projects?status=all&page=2")
    pg = ctx["pagination"]
    assert pg["page"] == 2 and pg["offset"] == 12 and pg["has_prev"] and pg["prev_page"] == 1
    assert "page" not in ctx["params"]
    _, first = render(app, c, "/projects?status=all")
    ids1 = {p["project_id"] for p in first["projects"]}
    ids2 = {p["project_id"] for p in ctx["projects"]}
    assert not ids1 & ids2
    _, ctx = render(app, c, "/projects?status=all&page=9999")
    assert ctx["pagination"]["page"] == ctx["pagination"]["pages"]
    assert ctx["projects"]


def test_list_student_matching_and_sort():
    c = client("student", 168)
    _, ctx = render(app, c, "/projects?matching=1&sort=match")
    assert ctx["is_student"] is True
    assert ctx["filters"]["matching"] is True and ctx["filters"]["sort"] == "match"
    assert ctx["params"] == {"status": "open", "matching": 1, "sort": "match"}
    expected = dev_sql("SELECT COUNT(*) AS n FROM project AS p WHERE p.status = 'open' "
                       "AND student_qualifies(168, p.project_id)")[0]["n"]
    assert ctx["pagination"]["total"] == expected
    assert all(p["qualifies"] is True for p in ctx["projects"])

    _, ctx = render(app, c, "/projects?sort=match&status=all")
    scores = [p["match_score"] for p in ctx["projects"]]
    assert all(s is not None for s in scores)
    assert scores == sorted(scores, reverse=True)
    best = dev_sql("SELECT MAX(project_match_score(168, project_id))::int AS m "
                   "FROM project")[0]["m"]
    assert scores[0] == best

    # faculty: no match options, no scores
    _, ctx = render(app, client("faculty", 1), "/projects?sort=match&matching=1")
    assert ctx["is_student"] is False and ctx["filters"]["sort"] == "newest"
    assert all(p["match_score"] is None and p["qualifies"] is None for p in ctx["projects"])


# --------------------------------------------------------------------------
# projects.detail
# --------------------------------------------------------------------------

DETAIL_KEYS = ["project", "requirements", "teams", "my_application", "is_owner", "is_member",
               "can_apply", "apply_block_reason", "match_score", "qualifies",
               "application_counts"]

PROJECT_DETAIL_SPEC = {"project_id": int, "title": str, "description": (str, NONE),
                       "deadline": date, "status": str, "project_type": str, "creator_id": int,
                       "creator_name": str, "creator_email": str, "sponsor_id": (int, NONE),
                       "sponsor_type": (str, NONE), "sponsor_name": (str, NONE),
                       "sponsor_detail": (str, NONE), "course_name": (str, NONE),
                       "company_name": (str, NONE), "subtype_label": str}

REQUIREMENT_SPEC = {"skill_id": int, "skill_name": str, "category": str,
                    "min_proficiency": int, "is_mandatory": bool,
                    "my_proficiency": (int, NONE), "met": (bool, NONE)}

TEAM_SPEC = {"team_no": int, "team_name": str, "size": int, "members": list}
MEMBER_SPEC = {"student_id": int, "name": str, "role": str, "joined_at": date,
               "is_creator": bool}


def detail_ctx(c, project_id):
    name, ctx = render(app, c, f"/projects/{project_id}")
    assert name == "projects/detail.html"
    check_context(ctx, DETAIL_KEYS, "detail")
    check_dict(ctx["project"], PROJECT_DETAIL_SPEC, "project")
    check_list(ctx["requirements"], REQUIREMENT_SPEC, "requirements")
    check_list(ctx["teams"], TEAM_SPEC, "teams")
    for team in ctx["teams"]:
        check_list(team["members"], MEMBER_SPEC, "members")
        assert team["size"] == len(team["members"])
    check_dict(ctx["application_counts"], APPLICATION_COUNTS_SPEC, "application_counts")
    counts = ctx["application_counts"]
    assert counts["total"] == counts["pending"] + counts["accepted"] + counts["rejected"]
    assert ctx["can_apply"] == (ctx["apply_block_reason"] is None)
    return ctx


def test_detail_visitor():
    ctx = detail_ctx(client(), 3)
    p = ctx["project"]
    assert p["title"] == "CarbonMate AI" and p["sponsor_detail"] == "Economics"
    assert p["company_name"] == "TerraMesh Technologies" and p["course_name"] is None
    assert ctx["apply_block_reason"] == "Sign in as a student to apply."
    assert ctx["match_score"] is None and ctx["qualifies"] is None
    assert all(r["my_proficiency"] is None and r["met"] is None for r in ctx["requirements"])
    assert ctx["teams"][0]["members"][0]["is_creator"] is True
    assert ctx["teams"][0]["members"][0]["student_id"] == 821
    assert "email" not in ctx["teams"][0]["members"][0]


def test_detail_student_fr15():
    ctx = detail_ctx(client("student", 1), 3)
    assert ctx["match_score"] == 33 and ctx["qualifies"] is False
    reqs = {r["skill_name"]: r for r in ctx["requirements"]}
    assert reqs["Project Management"]["met"] is True
    assert reqs["Project Management"]["is_mandatory"] is True
    assert reqs["Public Speaking"]["met"] is False
    assert [r["is_mandatory"] for r in ctx["requirements"]] == [True, True, False]
    assert ctx["is_owner"] is False


def test_detail_reasons():
    assert detail_ctx(client("faculty", 1), 3)["apply_block_reason"] == \
        "Only students can apply to projects."
    owner = detail_ctx(client("student", 821), 3)
    assert owner["is_owner"] is True and owner["apply_block_reason"] == "This is your project."

    member = dev_sql("SELECT m.student_id FROM membership m JOIN project p "
                     "ON p.project_id = m.project_id WHERE m.project_id = 3 "
                     "AND m.student_id <> p.creator_id LIMIT 1")[0]["student_id"]
    ctx = detail_ctx(client("student", member), 3)
    assert ctx["is_member"] is True
    assert ctx["apply_block_reason"] == "You are already a member of this project."

    row = dev_sql("SELECT a.student_id, a.project_id, a.status FROM application a "
                  "JOIN project p ON p.project_id = a.project_id "
                  "WHERE a.status <> 'accepted' AND NOT EXISTS (SELECT 1 FROM membership m "
                  "WHERE m.project_id = a.project_id AND m.student_id = a.student_id) "
                  "ORDER BY a.project_id LIMIT 1")[0]
    ctx = detail_ctx(client("student", row["student_id"]), row["project_id"])
    assert ctx["apply_block_reason"] == "You already applied to this project."
    check_dict(ctx["my_application"], {"status": str, "applied_on": date}, "my_application")
    assert ctx["my_application"]["status"] == row["status"]

    closed = dev_sql("SELECT project_id FROM project WHERE status = 'completed' "
                     "AND creator_id <> 168 AND NOT EXISTS (SELECT 1 FROM membership m "
                     "WHERE m.project_id = project.project_id AND m.student_id = 168) "
                     "AND NOT EXISTS (SELECT 1 FROM application a WHERE a.project_id = "
                     "project.project_id AND a.student_id = 168) LIMIT 1")[0]["project_id"]
    assert detail_ctx(client("student", 168), closed)["apply_block_reason"] == \
        "This project is not open for applications."

    late = dev_sql("SELECT project_id FROM project WHERE status = 'open' "
                   "AND deadline < CURRENT_DATE AND creator_id <> 168 "
                   "AND NOT EXISTS (SELECT 1 FROM membership m WHERE m.project_id = "
                   "project.project_id AND m.student_id = 168) "
                   "AND NOT EXISTS (SELECT 1 FROM application a WHERE a.project_id = "
                   "project.project_id AND a.student_id = 168) LIMIT 1")
    if late:
        assert detail_ctx(client("student", 168), late[0]["project_id"])[
            "apply_block_reason"] == "The application deadline has passed."


def test_detail_unknown_project_404():
    resp = client().get("/projects/999999")
    assert resp.status_code == 404


# --------------------------------------------------------------------------
# applications.mine
# --------------------------------------------------------------------------

MINE_SPEC = {"project_id": int, "title": str, "project_type": str, "project_status": str,
             "deadline": date, "creator_id": int, "creator_name": str, "subtype_label": str,
             "status": str, "applied_on": date, "match_score": (int, NONE),
             "team_no": (int, NONE), "team_name": (str, NONE), "role": (str, NONE)}


def test_mine():
    student = dev_sql("SELECT student_id FROM application GROUP BY student_id "
                      "HAVING COUNT(DISTINCT status) = 3 ORDER BY student_id LIMIT 1")
    sid = student[0]["student_id"] if student else 168
    c = client("student", sid)
    name, ctx = render(app, c, "/applications")
    assert name == "applications/mine.html"
    check_context(ctx, ["applications", "filter", "counts"], "mine")
    assert ctx["filter"] == "all"
    check_list(ctx["applications"], MINE_SPEC, "applications")
    check_dict(ctx["counts"], {"all": int, "pending": int, "accepted": int, "rejected": int},
               "counts")
    counts = ctx["counts"]
    assert counts["all"] == len(ctx["applications"])
    assert counts["all"] == counts["pending"] + counts["accepted"] + counts["rejected"]
    keys = [(a["applied_on"], a["project_id"]) for a in ctx["applications"]]
    assert keys == sorted(keys, reverse=True)
    for a in ctx["applications"]:
        if a["status"] == "accepted":
            assert a["team_no"] is not None and a["team_name"] and a["role"]
        else:
            assert a["team_no"] is None and a["team_name"] is None and a["role"] is None
    for status in ("pending", "accepted", "rejected"):
        _, ctx2 = render(app, c, f"/applications?status={status}")
        assert ctx2["filter"] == status
        assert len(ctx2["applications"]) == counts[status]
        assert all(a["status"] == status for a in ctx2["applications"])
        assert ctx2["counts"] == counts
    _, ctx3 = render(app, c, "/applications?status=nope")
    assert ctx3["filter"] == "all"


def test_mine_access():
    assert_redirect(client().get("/applications"), "/login?next=/applications")
    assert client("faculty", 1).get("/applications").status_code == 403


# --------------------------------------------------------------------------
# insights.index
# --------------------------------------------------------------------------

def _queries_from_file():
    path = os.path.join(ROOT, "database", "ziad_belcadi_team_11_aggregation_queries.sql")
    with open(path, encoding="utf-8") as f:
        text = f.read().replace("\r\n", "\n")
    return re.findall(r"-- Query (\d+): ([^\n]+)\n-- ([^\n]+)\n\n(SELECT.*?;)", text, re.S)


def test_insights():
    name, ctx = render(app, client(), "/insights")
    assert name == "insights/index.html"
    check_context(ctx, ["queries", "table_counts"], "insights")
    queries = ctx["queries"]
    assert [q["id"] for q in queries] == list(range(11, 21))
    check_list(queries, {"id": int, "title": str, "description": str, "sql": str,
                         "columns": list, "rows": list, "chart": (dict, NONE),
                         "error": (str, NONE)}, "queries")
    from_file = _queries_from_file()
    assert len(from_file) == 10
    for q, (num, title, description, sql) in zip(queries, from_file):
        assert q["id"] == int(num)
        assert q["title"] == title, (q["title"], title)
        assert q["description"] == description
        assert q["sql"] == sql, f"Q{num}: SQL differs from the file"
        assert q["error"] is None, f"Q{num}: {q['error']}"
        assert q["columns"] and q["rows"], f"Q{num}: empty result"
        assert all(isinstance(r, list) and len(r) == len(q["columns"]) for r in q["rows"])
        if q["chart"] is not None:
            assert q["chart"]["label"] in q["columns"] and q["chart"]["value"] in q["columns"]
            idx = q["columns"].index(q["chart"]["value"])
            assert all(isinstance(r[idx], NUMBER) for r in q["rows"])
    assert queries[8]["chart"] is None          # Q19
    q11 = queries[0]
    assert q11["columns"] == ["project_id", "title", "num_applications"]
    assert len(q11["rows"]) == 10

    tables = ctx["table_counts"]
    check_list(tables, {"table": str, "rows": int}, "table_counts")
    assert [t["table"] for t in tables] == [
        "student", "student_interest", "skill", "student_skill", "sponsor", "faculty",
        "organization", "project", "student_project", "startup_project",
        "project_requirement", "application", "team", "membership", "notification",
        "endorsement"]
    counts = {t["table"]: t["rows"] for t in tables}
    assert counts["skill"] == dev_sql("SELECT COUNT(*) AS n FROM skill")[0]["n"]
    assert counts["student"] == dev_sql("SELECT COUNT(*) AS n FROM student")[0]["n"]


# --------------------------------------------------------------------------
# CSRF on the BE-2 POST routes (nothing is written: refused before the view,
# and the accepted request withdraws an application that does not exist)
# --------------------------------------------------------------------------

def test_csrf_required_on_posts():
    secure = make_app(CSRF_ENABLED=True)
    c = secure.test_client()
    login_as(c, "student", 168)
    for url in ("/projects/new", "/projects/3/edit", "/projects/3/apply",
                "/projects/3/applications/1/accept", "/projects/3/applications/1/reject",
                "/projects/3/teams", "/projects/3/members/1/remove",
                "/applications/3/withdraw"):
        assert c.post(url, data={}).status_code == 400, url
        assert c.post(url, data={"csrf_token": "wrong"}).status_code == 400, url
    assert not dev_sql("SELECT 1 FROM application WHERE student_id = 168 AND project_id = 3")
    resp = c.post("/applications/3/withdraw", data={"csrf_token": "test-csrf-token"})
    assert_redirect(resp, "/applications")


TESTS = [
    test_index_visitor, test_index_signed_in_redirects,
    test_dashboard_visitor_redirects_to_login, test_dashboard_student,
    test_dashboard_project_owner, test_dashboard_faculty,
    test_list_default_visitor, test_list_card_project_3, test_list_filters,
    test_list_search_is_parameterized, test_list_pagination,
    test_list_student_matching_and_sort,
    test_detail_visitor, test_detail_student_fr15, test_detail_reasons,
    test_detail_unknown_project_404,
    test_mine, test_mine_access,
    test_insights,
    test_csrf_required_on_posts,
]


def main():
    return run_tests("BE-2 pages (read only)", TESTS)


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
