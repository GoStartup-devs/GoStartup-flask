"""FE-2 render test: renders every FE-2 template with fake contexts that follow
docs/CONTRACT.md section 8 (visitor / student / owner / member / faculty,
empty lists, validation errors), checks the HTML and writes it to a preview
folder OUTSIDE the repository.

Run from the repository root:
    .venv/Scripts/python.exe tests/fe2_render.py [output_dir]

Default output folder: <system temp>/gostartup_fe2_preview (or $FE2_PREVIEW_DIR).
The static folder is copied next to the HTML files, so the previews can be
viewed with any static file server, e.g.
    .venv/Scripts/python.exe -m http.server 5102 -d <output_dir>

The database is only READ (skill list, aggregation queries for the insights
page, table row counts); the script falls back to built-in samples when the
database is not reachable.
"""
import os
import re
import shutil
import sys
import tempfile
import traceback
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from html.parser import HTMLParser

from helpers import ROOT, dev_sql, make_app  # noqa: E402  (also sets sys.path)

from flask import g, render_template, render_template_string  # noqa: E402

from app.utils import paginate  # noqa: E402

TODAY = date.today()

# The new app shell (docs/DESIGN.md 2.1) renders the band blocks; until base.html
# has them, content placed in band_title / band_hero is not checked.
BAND = "band_hero" in open(os.path.join(ROOT, "app", "templates", "base.html"), encoding="utf-8").read()


def days(n):
    return TODAY + timedelta(days=n)


# --------------------------------------------------------------------------
# Users
# --------------------------------------------------------------------------
VISITOR = None
STUDENT = {"kind": "student", "id": 168, "name": "Leo Silva", "email": "leo.silva@aui.ma"}
OWNER = {"kind": "student", "id": 821, "name": "Salma Idrissi", "email": "salma.idrissi@aui.ma"}
FACULTY = {"kind": "faculty", "id": 1, "name": "Dr. Amara Okafor", "email": "amara.okafor@aui.ma"}


# --------------------------------------------------------------------------
# Read-only data from gostartup_dev (with fallbacks)
# --------------------------------------------------------------------------
FALLBACK_SKILLS = [
    {"skill_id": 38, "skill_name": "Excel", "category": "Business", "parent_skill_name": None},
    {"skill_id": 34, "skill_name": "Financial Modeling", "category": "Business", "parent_skill_name": None},
    {"skill_id": 12, "skill_name": "Public Speaking", "category": "Communication", "parent_skill_name": None},
    {"skill_id": 3, "skill_name": "SQL Databases", "category": "Databases", "parent_skill_name": None},
    {"skill_id": 5, "skill_name": "Machine Learning", "category": "Data Science", "parent_skill_name": None},
    {"skill_id": 11, "skill_name": "Project Management", "category": "Management", "parent_skill_name": None},
    {"skill_id": 13, "skill_name": "JavaScript", "category": "Programming", "parent_skill_name": None},
    {"skill_id": 1, "skill_name": "Python", "category": "Programming", "parent_skill_name": None},
]


def load_skills():
    try:
        rows = dev_sql(
            "SELECT sk.skill_id, sk.skill_name, sk.category, par.skill_name AS parent_skill_name "
            "FROM skill AS sk LEFT JOIN skill AS par ON par.skill_id = sk.parent_skill_id "
            "ORDER BY sk.category, sk.skill_name")
        return rows or FALLBACK_SKILLS, True
    except Exception as exc:  # database not reachable
        print(f"  (database not available, using sample skills: {exc.__class__.__name__})")
        return FALLBACK_SKILLS, False


CHARTS = {11: ("title", "num_applications"), 12: ("status", "percentage"),
          13: ("skill_name", "num_students"), 14: ("category", "num_skills"),
          15: ("org_type", "num_projects"), 16: ("skill_name", "num_open_projects"),
          17: ("faculty_name", "num_endorsements"), 18: ("project_type", "avg_team_size"),
          19: None, 20: ("type", "total")}

TABLES = ["student", "student_interest", "skill", "student_skill", "sponsor", "faculty",
          "organization", "project", "student_project", "startup_project",
          "project_requirement", "application", "team", "membership", "notification",
          "endorsement"]


def parse_query_file():
    """Q11..Q20 metadata + SQL from the course aggregation file (read only)."""
    path = os.path.join(ROOT, "database", "ziad_belcadi_team_11_aggregation_queries.sql")
    text = open(path, encoding="utf-8").read()
    parts = re.split(r"^-- Query (\d+): (.+)$", text, flags=re.M)
    queries = []
    for i in range(1, len(parts), 3):
        qid, title, body = int(parts[i]), parts[i + 1].strip(), parts[i + 2]
        lines = body.strip().splitlines()
        description = lines[0].lstrip("- ").strip()
        sql = body[body.index("SELECT"):body.index(";") + 1]
        queries.append({"id": qid, "title": title, "description": description, "sql": sql})
    return queries


def load_insights(db_ok):
    queries = []
    for q in parse_query_file():
        chart = CHARTS.get(q["id"])
        item = dict(q, columns=[], rows=[], error=None,
                    chart={"label": chart[0], "value": chart[1]} if chart else None)
        if db_ok:
            try:
                rows = dev_sql(q["sql"])
                item["columns"] = list(rows[0].keys()) if rows else []
                item["rows"] = [list(r.values()) for r in rows]
            except Exception as exc:
                item["error"] = str(exc).splitlines()[0]
        else:
            item["columns"] = ["label", "value"]
            item["rows"] = [["Sample A", 12], ["Sample B", Decimal("7.5")], ["Sample C", 3]]
            item["chart"] = {"label": "label", "value": "value"} if chart else None
        queries.append(item)
    counts = []
    for table in TABLES:
        try:
            n = dev_sql(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"] if db_ok else 100  # fixed table names
        except Exception:
            n = 0
        counts.append({"table": table, "rows": n})
    return queries, counts


# --------------------------------------------------------------------------
# Sample contexts (CONTRACT.md section 8)
# --------------------------------------------------------------------------
def card(pid, title, ptype="startup", status="open", score=None, qualifies=None,
         skills=("Project Management", "Public Speaking", "Business Analysis"),
         sponsor=("Dr. Amara Okafor", "faculty"), deadline=40, apps=12,
         description="Product prototype for a subscription mobile app that helps students "
                     "measure and reduce the carbon footprint of their daily commute. "
                     "We need people who can talk to users, build the backend and pitch."):
    return {
        "project_id": pid, "title": title, "description": description,
        "deadline": days(deadline), "status": status, "project_type": ptype,
        "creator_id": 821, "creator_name": "Salma Idrissi",
        "subtype_label": "TerraMesh Technologies" if ptype == "startup" else "CSC 3326 Database Systems",
        "sponsor_name": sponsor[0] if sponsor else None,
        "sponsor_type": sponsor[1] if sponsor else None,
        "required_skills": list(skills), "num_applications": apps,
        "match_score": score, "qualifies": qualifies,
    }


def project_cards(student=True):
    s = (lambda v: v if student else None)
    return [
        card(3, "CarbonMate AI", score=s(100), qualifies=s(True), apps=12),
        card(17, "Campus Ride Share", ptype="student", score=s(67), qualifies=s(True),
             skills=("Python", "SQL Databases", "Web Development", "UI/UX Design",
                     "Public Speaking", "Mobile Development", "Project Management"),
             sponsor=("TechNova Inc.", "organization"), deadline=3, apps=25),
        card(42, "Smart Library Seat Finder with an Extremely Long Title That Wraps", ptype="student",
             score=s(33), qualifies=s(False), sponsor=None, deadline=0, apps=1,
             description=None),
        card(58, "Atlas Microfinance", score=s(50), qualifies=s(False), deadline=95, apps=0,
             skills=("Financial Modeling", "Excel")),
        card(61, "No Requirement Hackathon", ptype="student", score=None, qualifies=s(False),
             skills=(), deadline=12, apps=4),
        card(77, "Ifrane Tourism Guide", status="in_progress", score=s(80), qualifies=s(True),
             deadline=-6, apps=9),
    ]


def list_ctx(user, *, filtered=False, empty=False, page=1):
    is_student = bool(user and user["kind"] == "student")
    projects = [] if empty else project_cards(student=is_student)
    total = 0 if empty else (144 if not filtered else len(projects))
    filters = {"q": "", "skill_id": None, "project_type": "", "status": "open",
               "matching": False, "sort": "newest"}
    params = {"status": "open"}
    if filtered:
        filters.update(q="app", skill_id=3, project_type="startup", status="all",
                       matching=is_student, sort="match" if is_student else "deadline")
        params = {"q": "app", "skill_id": 3, "project_type": "startup", "status": "all",
                  "sort": filters["sort"]}
        if is_student:
            params["matching"] = 1
    return dict(projects=projects, filters=filters, all_skills=SKILLS, is_student=is_student,
                pagination=paginate(total, page, 12), params=params)


def detail_ctx(kind):
    """kind: visitor | student_can_apply | student_weak | applicant_pending |
    applicant_rejected | member | owner | faculty | bare | closed"""
    project = {"project_id": 3, "title": "CarbonMate AI",
               "description": "Product prototype for a subscription mobile app.\n\n"
                              "Phase 1: interviews with 30 students.\nPhase 2: MVP <beta>.",
               "deadline": days(41), "status": "open", "project_type": "startup",
               "creator_id": 821, "creator_name": "Salma Idrissi",
               "creator_email": "salma.idrissi@aui.ma",
               "sponsor_id": 1, "sponsor_type": "faculty", "sponsor_name": "Dr. Amara Okafor",
               "sponsor_detail": "Economics", "course_name": None,
               "company_name": "TerraMesh Technologies", "subtype_label": "TerraMesh Technologies"}
    student_view = kind not in ("visitor", "faculty", "bare_visitor")
    reqs = [
        {"skill_id": 11, "skill_name": "Project Management", "category": "Management",
         "min_proficiency": 3, "is_mandatory": True, "my_proficiency": 3, "met": True},
        {"skill_id": 12, "skill_name": "Public Speaking", "category": "Communication",
         "min_proficiency": 3, "is_mandatory": True, "my_proficiency": None, "met": False},
        {"skill_id": 39, "skill_name": "Business Analysis", "category": "Business",
         "min_proficiency": 2, "is_mandatory": False, "my_proficiency": 1, "met": False},
    ]
    if kind == "student_can_apply":
        reqs[1].update(my_proficiency=4, met=True)
    if not student_view:
        for r in reqs:
            r.update(my_proficiency=None, met=None)
    teams = [
        {"team_no": 1, "team_name": "CarbonMate Core Team", "size": 3, "members": [
            {"student_id": 821, "name": "Salma Idrissi", "role": "Project Lead",
             "joined_at": days(-95), "is_creator": True},
            {"student_id": 168, "name": "Leo Silva", "role": "Developer",
             "joined_at": days(-40), "is_creator": False},
            {"student_id": 1, "name": "Tahir Ye", "role": "Member",
             "joined_at": days(-12), "is_creator": False}]},
        {"team_no": 2, "team_name": "Design Squad", "size": 0, "members": []},
    ]
    ctx = dict(project=project, requirements=reqs, teams=teams, my_application=None,
               is_owner=False, is_member=False, can_apply=False,
               apply_block_reason="Sign in as a student to apply.",
               match_score=None, qualifies=None,
               application_counts={"total": 12, "pending": 5, "accepted": 4, "rejected": 3})
    if student_view:
        met = sum(1 for r in reqs if r["met"])
        ctx.update(match_score=round(100 * met / len(reqs)),
                   qualifies=all(r["met"] for r in reqs if r["is_mandatory"]))
    if kind == "student_can_apply":
        ctx.update(can_apply=True, apply_block_reason=None)
    elif kind == "student_weak":
        ctx.update(can_apply=True, apply_block_reason=None)
    elif kind == "applicant_pending":
        ctx.update(my_application={"status": "pending", "applied_on": TODAY},
                   apply_block_reason="You already applied to this project.")
    elif kind == "applicant_rejected":
        ctx.update(my_application={"status": "rejected", "applied_on": days(-20)},
                   apply_block_reason="You already applied to this project.")
    elif kind == "member":
        ctx.update(my_application={"status": "accepted", "applied_on": days(-45)},
                   is_member=True, apply_block_reason="You are already a member of this project.")
    elif kind == "owner":
        ctx.update(is_owner=True, is_member=True, apply_block_reason="This is your project.")
    elif kind == "faculty":
        ctx.update(apply_block_reason="Only students can apply to projects.")
    elif kind == "closed":
        project.update(status="completed", deadline=days(-30))
        ctx.update(apply_block_reason="This project is not open for applications.")
    elif kind == "bare_visitor":
        project.update(description=None, sponsor_id=None, sponsor_type=None, sponsor_name=None,
                       sponsor_detail=None, project_type="student", company_name=None,
                       course_name="CSC 3326", subtype_label="CSC 3326")
        ctx.update(requirements=[], teams=[],
                   application_counts={"total": 0, "pending": 0, "accepted": 0, "rejected": 0})
    return ctx


SPONSORS = {
    "faculty": [{"sponsor_id": 1, "name": "Dr. Amara Okafor", "detail": "Economics"},
                {"sponsor_id": 7, "name": "Dr. Youssef Benali", "detail": "Computer Science"}],
    "organization": [{"sponsor_id": 61, "name": "TechNova Inc.", "detail": "Technology"},
                     {"sponsor_id": 75, "name": "Atlas Ventures", "detail": None}],
}


def form_ctx(variant):
    """variant: new | new_errors | edit | edit_errors"""
    base = dict(mode="new", project=None,
                form={"title": "", "description": "", "deadline": "", "project_type": "student",
                      "course_name": "", "company_name": "", "sponsor_id": "", "status": "open",
                      "team_name": ""},
                requirements=[{"skill_id": None, "min_proficiency": 3, "is_mandatory": True}],
                errors={}, all_skills=SKILLS, sponsors=SPONSORS,
                statuses=["open", "in_progress", "completed"], min_deadline=TODAY.isoformat())
    if variant == "new_errors":
        base["form"].update(title="Campus Ride Share", description="Carpooling between Ifrane "
                            "and Fes.\r\nLine two & <tags>.", deadline=days(-1).isoformat(),
                            project_type="startup", company_name="", sponsor_id="61",
                            team_name="")
        base["requirements"] = [
            {"skill_id": 3, "min_proficiency": 4, "is_mandatory": True},
            {"skill_id": 3, "min_proficiency": 2, "is_mandatory": False},
            {"skill_id": None, "min_proficiency": 3, "is_mandatory": False},
        ]
        base["errors"] = {"deadline": "The deadline cannot be in the past.",
                          "company_name": "Company name is required for a startup project (max 50 characters).",
                          "requirements": "Each skill can only be listed once.",
                          "form": "Database error: something went wrong."}
    elif variant == "new_no_type":
        base["form"].update(project_type="", title="Untyped")
        base["errors"] = {"project_type": "Choose a project type."}
    elif variant in ("edit", "edit_errors", "edit_student"):
        base.update(mode="edit", min_deadline=None,
                    project={"project_id": 3, "title": "CarbonMate AI",
                             "project_type": "startup", "status": "open"})
        base["form"] = {"title": "CarbonMate AI", "description": "Product prototype.",
                        "deadline": days(41).isoformat(), "project_type": "startup",
                        "course_name": "", "company_name": "TerraMesh Technologies",
                        "sponsor_id": "1", "status": "open", "team_name": ""}
        base["requirements"] = [
            {"skill_id": 11, "min_proficiency": 3, "is_mandatory": True},
            {"skill_id": 12, "min_proficiency": 3, "is_mandatory": True},
            {"skill_id": 39 if any(s["skill_id"] == 39 for s in SKILLS) else 1,
             "min_proficiency": 2, "is_mandatory": False},
        ]
        if variant == "edit_errors":
            base["form"]["status"] = "bogus"
            base["errors"] = {"status": "Choose a valid status.",
                              "title": "Title is required."}
            base["form"]["title"] = ""
        if variant == "edit_student":
            base["project"]["project_type"] = "student"
            base["form"].update(project_type="student", course_name="CSC 3326",
                                company_name="", sponsor_id="", status="completed",
                                deadline=days(-10).isoformat())
    return base


def manage_ctx(variant):
    teams = [
        {"team_no": 1, "team_name": "CarbonMate Core Team", "size": 2, "members": [
            {"student_id": 821, "name": "Salma Idrissi", "email": "salma.idrissi@aui.ma",
             "role": "Project Lead", "joined_at": days(-95), "is_creator": True},
            {"student_id": 168, "name": "Leo Silva", "email": "leo.silva@aui.ma",
             "role": "Developer", "joined_at": days(-40), "is_creator": False}]},
        {"team_no": 2, "team_name": "Design Squad", "size": 0, "members": []},
    ]
    apps = [
        {"student_id": 1, "name": "Tahir Ye", "email": "tahir.ye@aui.ma", "status": "pending",
         "applied_on": days(-2), "match_score": 100, "qualifies": True, "num_skills": 6,
         "team_no": None, "team_name": None, "role": None},
        {"student_id": 22, "name": "Imane El Fassi", "email": "imane.elfassi@aui.ma",
         "status": "pending", "applied_on": days(-9), "match_score": 33, "qualifies": False,
         "num_skills": 2, "team_no": None, "team_name": None, "role": None},
        {"student_id": 168, "name": "Leo Silva", "email": "leo.silva@aui.ma", "status": "accepted",
         "applied_on": days(-41), "match_score": 67, "qualifies": True, "num_skills": 7,
         "team_no": 1, "team_name": "CarbonMate Core Team", "role": "Developer"},
        {"student_id": 35, "name": "Omar Haddad", "email": "omar.haddad@aui.ma", "status": "rejected",
         "applied_on": days(-60), "match_score": None, "qualifies": None, "num_skills": 0,
         "team_no": None, "team_name": None, "role": None},
    ]
    ctx = dict(project={"project_id": 3, "title": "CarbonMate AI", "status": "open",
                        "project_type": "startup", "deadline": days(5),
                        "subtype_label": "TerraMesh Technologies"},
               applications=apps, filter="all",
               application_counts={"total": 4, "pending": 2, "accepted": 1, "rejected": 1},
               teams=teams, default_role="Member")
    if variant == "pending_empty":
        ctx.update(applications=[], filter="pending",
                   application_counts={"total": 2, "pending": 0, "accepted": 1, "rejected": 1})
    elif variant == "empty_no_teams":
        ctx.update(applications=[apps[0]], filter="all", teams=[],
                   application_counts={"total": 1, "pending": 1, "accepted": 0, "rejected": 0})
    elif variant == "all_empty":
        ctx.update(applications=[], application_counts={"total": 0, "pending": 0,
                                                        "accepted": 0, "rejected": 0})
    return ctx


def mine_ctx(variant):
    apps = [
        {"project_id": 3, "title": "CarbonMate AI", "project_type": "startup",
         "project_status": "open", "deadline": days(41), "creator_id": 821,
         "creator_name": "Salma Idrissi", "subtype_label": "TerraMesh Technologies",
         "status": "pending", "applied_on": TODAY, "match_score": 33,
         "team_no": None, "team_name": None, "role": None},
        {"project_id": 12, "title": "Study Chatbot", "project_type": "student",
         "project_status": "in_progress", "deadline": days(-20), "creator_id": 44,
         "creator_name": "Karim Tazi", "subtype_label": "CSC 4301 Artificial Intelligence",
         "status": "accepted", "applied_on": days(-60), "match_score": 100,
         "team_no": 1, "team_name": "Chatbot Core Team", "role": "Developer"},
        {"project_id": 19, "title": "Souk Market Analytics", "project_type": "startup",
         "project_status": "open", "deadline": days(10), "creator_id": 51,
         "creator_name": "Hiba Amrani", "subtype_label": "SoukData",
         "status": "rejected", "applied_on": days(-15), "match_score": None,
         "team_no": None, "team_name": None, "role": None},
    ]
    if variant == "all":
        return dict(applications=apps, filter="all",
                    counts={"all": 3, "pending": 1, "accepted": 1, "rejected": 1})
    if variant == "pending_empty":
        return dict(applications=[], filter="pending",
                    counts={"all": 2, "pending": 0, "accepted": 1, "rejected": 1})
    return dict(applications=[], filter="all",
                counts={"all": 0, "pending": 0, "accepted": 0, "rejected": 0})


def dashboard_ctx(variant):
    student = {"student_id": 168, "first_name": "Leo", "last_name": "Silva",
               "email": "leo.silva@aui.ma", "birth_date": date(2003, 8, 25)}
    if variant == "empty":
        return dict(student=student,
                    stats={"unread_notifications": 0, "pending_applications": 0,
                           "accepted_applications": 0, "my_projects": 0, "my_teams": 0,
                           "skills": 0, "endorsements": 0},
                    recommended=[], recent_notifications=[], my_projects=[], my_teams=[])
    return dict(
        student=student,
        stats={"unread_notifications": 3, "pending_applications": 2, "accepted_applications": 1,
               "my_projects": 1, "my_teams": 2, "skills": 7, "endorsements": 1},
        recommended=project_cards()[:4],
        recent_notifications=[
            {"notif_no": 5, "type": "match",
             "content": "Open project CarbonMate AI matches your skill profile.",
             "is_read": False, "created_at": TODAY, "related_project_id": 3,
             "project_title": "CarbonMate AI"},
            {"notif_no": 4, "type": "application",
             "content": "Your application to Study Chatbot was accepted.",
             "is_read": False, "created_at": days(-1), "related_project_id": 12,
             "project_title": "Study Chatbot"},
            {"notif_no": 3, "type": "system",
             "content": "Dr. Amara Okafor endorsed your SQL Databases skill.",
             "is_read": True, "created_at": days(-9), "related_project_id": None,
             "project_title": None},
            {"notif_no": 2, "type": "team", "content": None, "is_read": True,
             "created_at": days(-50), "related_project_id": 12, "project_title": "Study Chatbot"},
        ],
        my_projects=[{"project_id": 321, "title": "Campus Ride Share", "status": "open",
                      "project_type": "student", "deadline": days(58), "pending_count": 2,
                      "member_count": 3, "team_count": 1, "notified_count": 23},
                     {"project_id": 300, "title": "Old Idea", "status": "completed",
                      "project_type": "startup", "deadline": days(-100), "pending_count": 0,
                      "member_count": 1, "team_count": 1, "notified_count": 1}],
        my_teams=[{"project_id": 321, "title": "Campus Ride Share", "project_status": "open",
                   "team_no": 1, "team_name": "Campus Ride Share Core Team",
                   "role": "Project Lead", "joined_at": days(-3), "is_owner": True},
                  {"project_id": 12, "title": "Study Chatbot", "project_status": "in_progress",
                   "team_no": 1, "team_name": "Chatbot Core Team", "role": "Developer",
                   "joined_at": days(-60), "is_owner": False}],
    )


def faculty_ctx(variant):
    faculty = {"faculty_id": 1, "sponsor_id": 1, "faculty_name": "Dr. Amara Okafor",
               "department": "Economics", "email": "amara.okafor@aui.ma"}
    if variant == "empty":
        return dict(faculty=faculty,
                    stats={"endorsements_given": 0, "students_endorsed": 0,
                           "sponsored_projects": 0, "open_sponsored_projects": 0},
                    recent_endorsements=[], sponsored_projects=[])
    return dict(
        faculty=faculty,
        stats={"endorsements_given": 4, "students_endorsed": 4, "sponsored_projects": 3,
               "open_sponsored_projects": 1},
        recent_endorsements=[
            {"student_id": 168, "student_name": "Leo Silva", "skill_id": 3,
             "skill_name": "SQL Databases", "endorsed_on": days(-42)},
            {"student_id": 1, "student_name": "Tahir Ye", "skill_id": 11,
             "skill_name": "Project Management", "endorsed_on": days(-70)}],
        sponsored_projects=[
            {"project_id": 3, "title": "CarbonMate AI", "status": "open",
             "project_type": "startup", "deadline": days(41), "creator_id": 821,
             "creator_name": "Salma Idrissi", "member_count": 4, "num_applications": 12},
            {"project_id": 9, "title": "Atlas Library", "status": "completed",
             "project_type": "student", "deadline": days(-200), "creator_id": 40,
             "creator_name": "Nora Lahlou", "member_count": 2, "num_applications": 5}],
    )


# --------------------------------------------------------------------------
# HTML checks
# --------------------------------------------------------------------------
class PageChecker(HTMLParser):
    """Collects forms (method, action, field names), element ids outside
    <template>, and text nodes that print a Python None."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self.current = [], None
        self.ids, self.in_template, self.none_text = Counter(), 0, []
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "template":
            self.in_template += 1
        if tag == "script":
            self.in_script = True
        if a.get("id") and not self.in_template:
            self.ids[a["id"]] += 1
        if tag == "form":
            self.current = {"method": (a.get("method") or "get").lower(),
                            "action": a.get("action"), "fields": [],
                            "in_template": bool(self.in_template)}
            self.forms.append(self.current)
        elif self.current is not None and a.get("name") and tag in ("input", "select", "textarea", "button"):
            self.current["fields"].append(a["name"])
        for key, value in a.items():
            if value == "None":
                self.none_text.append(f'{tag}[{key}="None"]')

    def handle_endtag(self, tag):
        if tag == "template":
            self.in_template -= 1
        if tag == "script":
            self.in_script = False
        if tag == "form":
            self.current = None

    def handle_data(self, data):
        if not self.in_script and re.search(r"\bNone\b", data):
            self.none_text.append(data.strip()[:80])


def check_html(html):
    checker = PageChecker()
    checker.feed(html)
    problems = []
    for f in checker.forms:
        if f["method"] == "post" and "csrf_token" not in f["fields"]:
            problems.append(f"POST form to {f['action']} has no csrf_token")
    dup = [i for i, n in checker.ids.items() if n > 1]
    if dup:
        problems.append(f"duplicate ids: {dup[:5]}")
    if checker.none_text:
        problems.append(f"'None' printed: {checker.none_text[:3]}")
    if "Undefined" in html or "__INDEX__" in html.split("<template", 1)[0]:
        problems.append("undefined value or stray __INDEX__ outside <template>")
    return checker, problems


# --------------------------------------------------------------------------
# Scenarios
# --------------------------------------------------------------------------
def scenarios():
    """(name, url, user, template, context, extra_check)"""
    S = []

    def add(name, url, user, template, ctx, check=None):
        S.append((name, url, user, template, ctx, check))

    def has(*needles):
        def check(html, checker):
            return [f"missing {n!r}" for n in needles if n not in html]
        return check

    def list_fields(html, checker):
        get_forms = [f for f in checker.forms if f["action"] == "/projects" and f["method"] == "get"]
        if not get_forms:
            return ["no GET filter form to /projects"]
        names = set(get_forms[0]["fields"])
        need = {"q", "skill_id", "project_type", "status", "sort"}
        return [f"filter field {n} missing" for n in need - names]

    # projects.list
    add("list_visitor", "/projects", VISITOR, "projects/list.html", list_ctx(VISITOR), list_fields)
    add("list_student", "/projects", STUDENT, "projects/list.html", list_ctx(STUDENT),
        lambda h, c: list_fields(h, c) + has('name="matching"', "Best match", "100% match")(h, c))
    add("list_student_filtered_p2", "/projects", STUDENT, "projects/list.html",
        list_ctx(STUDENT, filtered=True, page=1),
        has('<option value="3" selected>', 'name="matching" value="1" checked',
            'name="project_type" value="startup" checked', 'name="status" value="all" checked',
            'name="sort" value="match" checked', "Reset"))
    add("list_student_many_pages", "/projects?page=5", STUDENT, "projects/list.html",
        dict(list_ctx(STUDENT), pagination=paginate(144, 5, 12)), has("pagination"))
    add("list_faculty", "/projects", FACULTY, "projects/list.html", list_ctx(FACULTY))
    add("list_empty_filtered", "/projects", STUDENT, "projects/list.html",
        list_ctx(STUDENT, filtered=True, empty=True), has("Clear filters"))
    add("list_empty_visitor", "/projects", VISITOR, "projects/list.html",
        list_ctx(VISITOR, empty=True))
    add("list_empty_student", "/projects", STUDENT, "projects/list.html",
        list_ctx(STUDENT, empty=True), has("Create a project"))

    # projects.detail
    add("detail_visitor", "/projects/3", VISITOR, "projects/detail.html", detail_ctx("visitor"),
        has("Sign in to apply", "/login?next=/projects/3"))
    add("detail_student_can_apply", "/projects/3", STUDENT, "projects/detail.html",
        detail_ctx("student_can_apply"), has('action="/projects/3/apply"', "you qualify", "67<span class=\"big-number__unit\">"))
    add("detail_student_weak", "/projects/3", STUDENT, "projects/detail.html",
        detail_ctx("student_weak"), has("missing Public Speaking", "Not met", "min 3"))
    add("detail_applicant_pending", "/projects/3", STUDENT, "projects/detail.html",
        detail_ctx("applicant_pending"), has('action="/applications/3/withdraw"', 'value="/projects/3"'))
    add("detail_applicant_rejected", "/projects/3", STUDENT, "projects/detail.html",
        detail_ctx("applicant_rejected"))
    add("detail_member", "/projects/3", STUDENT, "projects/detail.html", detail_ctx("member"),
        has("See my team", "Accepted"))
    add("detail_owner", "/projects/3", OWNER, "projects/detail.html", detail_ctx("owner"),
        has("/projects/3/manage", "/projects/3/edit", "5 pending"))
    add("detail_faculty", "/projects/3", FACULTY, "projects/detail.html", detail_ctx("faculty"),
        has("Only students can apply to projects."))
    add("detail_closed", "/projects/3", STUDENT, "projects/detail.html", detail_ctx("closed"),
        has("This project is not open for applications."))
    add("detail_bare_visitor", "/projects/3", VISITOR, "projects/detail.html",
        detail_ctx("bare_visitor"), has("No sponsor", "No teams have been formed yet."))

    # projects.new / projects.edit
    def req_names(expected_rows):
        def check(html, checker):
            post = [f for f in checker.forms if f["method"] == "post" and not f["in_template"]
                    and f["action"] in ("/projects/new", "/projects/3/edit")]
            fields = post[0]["fields"] if post else []
            probs = []
            for i in range(expected_rows):
                for suffix in ("skill_id", "min_proficiency", "is_mandatory"):
                    if f"req-{i}-{suffix}" not in fields:
                        probs.append(f"req-{i}-{suffix} missing")
            if f"req-{expected_rows}-skill_id" in fields:
                probs.append("too many requirement rows")
            if "req-__INDEX__-skill_id" not in html:
                probs.append("row <template> missing")
            if f'data-next-index="{expected_rows}"' not in html:
                probs.append("data-next-index wrong")
            return probs
        return check

    add("form_new", "/projects/new", STUDENT, "projects/form.html", form_ctx("new"),
        lambda h, c: req_names(1)(h, c) + has('name="team_name"', 'name="course_name"',
                                              'name="company_name"', "Publish project",
                                              'min="%s"' % TODAY.isoformat())(h, c))
    add("form_new_errors", "/projects/new", STUDENT, "projects/form.html", form_ctx("new_errors"),
        lambda h, c: req_names(3)(h, c) + has("Each skill can only be listed once.",
                                              "Database error", "The deadline cannot be in the past.",
                                              'value="startup" data-project-type checked',
                                              '<option value="61" selected>',
                                              "&lt;tags&gt;")(h, c))
    add("form_new_no_type", "/projects/new", STUDENT, "projects/form.html", form_ctx("new_no_type"),
        has("Choose a project type."))
    add("form_edit", "/projects/3/edit", OWNER, "projects/form.html", form_ctx("edit"),
        lambda h, c: req_names(3)(h, c) + has('name="status"', "Save changes",
                                              'action="/projects/3/edit"', "cannot be changed",
                                              '<option value="1" selected>')(h, c)
        + (["edit form must not post team_name"] if 'name="team_name"' in h else [])
        + (["edit form must not post project_type"] if 'name="project_type"' in h else []))
    add("form_edit_errors", "/projects/3/edit", OWNER, "projects/form.html",
        form_ctx("edit_errors"), has("Choose a valid status.", "Title is required."))
    add("form_edit_student", "/projects/3/edit", OWNER, "projects/form.html",
        form_ctx("edit_student"), has('name="course_name"', '<option value="completed" selected>'))

    # projects.manage
    def manage_check(html, checker):
        probs = []
        accept = [f for f in checker.forms if f["action"] and f["action"].endswith("/accept")]
        if len(accept) != 2:
            probs.append(f"expected 2 accept forms, got {len(accept)}")
        for f in accept:
            for name in ("team_no", "new_team_name", "role"):
                if name not in f["fields"]:
                    probs.append(f"accept form lacks {name}")
        for needle in ("/projects/3/applications/1/reject", "/projects/3/members/168/remove",
                       "/projects/3/teams", 'data-confirm="Reject this application?"',
                       'data-confirm="Remove this member from the project?"',
                       "Design Squad (0 members)", '<option value="new"'):
            if needle not in html:
                probs.append(f"missing {needle!r}")
        if "/projects/3/members/821/remove" in html:
            probs.append("creator must not have a remove button")
        return probs

    add("manage_all", "/projects/3/manage", OWNER, "projects/manage.html", manage_ctx("all"),
        manage_check)
    add("manage_pending_empty", "/projects/3/manage?status=pending", OWNER, "projects/manage.html",
        manage_ctx("pending_empty"), has("No pending applications"))
    add("manage_no_teams", "/projects/3/manage", OWNER, "projects/manage.html",
        manage_ctx("empty_no_teams"), has("team-new-active", '<option value="new" selected>'))
    add("manage_all_empty", "/projects/3/manage", OWNER, "projects/manage.html",
        manage_ctx("all_empty"), has("No applications yet"))

    # applications.mine
    add("mine_all", "/applications", STUDENT, "applications/mine.html", mine_ctx("all"),
        has('action="/applications/3/withdraw"', 'data-confirm="Withdraw your application?"',
            "Chatbot Core Team"))
    add("mine_pending_empty", "/applications?status=pending", STUDENT, "applications/mine.html",
        mine_ctx("pending_empty"), has("No pending applications."))
    add("mine_empty", "/applications", STUDENT, "applications/mine.html", mine_ctx("empty"),
        has("Browse projects"))

    # main.dashboard
    add("dashboard_student", "/dashboard", STUDENT, "dashboard.html", dashboard_ctx("full"),
        has("Pending applications", "23 students notified", "/projects/321/manage",
            "Recent notifications", "Campus Ride Share Core Team", "quick-action",
            *(("Student #168", "story__ring") if BAND else ())))
    add("dashboard_student_empty", "/dashboard", STUDENT, "dashboard.html",
        dashboard_ctx("empty"), has("Add skills to your profile to get recommendations",
                                    "Create a project"))
    add("dashboard_faculty", "/dashboard", FACULTY, "dashboard_faculty.html", faculty_ctx("full"),
        has("Find students to endorse", "/students/168", "Endorsements given",
            *(("Faculty &middot; Economics",) if BAND else ())))
    add("dashboard_faculty_empty", "/dashboard", FACULTY, "dashboard_faculty.html",
        faculty_ctx("empty"))

    # insights.index
    def insights_check(html, checker):
        probs = [f"missing card q{i}" for i in range(11, 21) if f'id="q{i}"' not in html]
        if html.count("Show SQL") != len(INSIGHTS[0]):
            probs.append("one <details> per query expected")
        if "bar__fill" not in html:
            probs.append("no bar chart rendered")
        return probs

    add("insights_visitor", "/insights", VISITOR, "insights/index.html",
        dict(queries=INSIGHTS[0], table_counts=INSIGHTS[1]), insights_check)
    broken = [dict(q) for q in INSIGHTS[0]]
    broken[0].update(error='relation "projet" does not exist', columns=[], rows=[])
    broken[1].update(rows=[])
    add("insights_error_student", "/insights", STUDENT, "insights/index.html",
        dict(queries=broken, table_counts=INSIGHTS[1]), has("could not be run",
                                                            "The query returned no rows."))
    return S


# --------------------------------------------------------------------------
def main():
    global SKILLS, INSIGHTS
    out = (sys.argv[1] if len(sys.argv) > 1 else
           os.environ.get("FE2_PREVIEW_DIR") or os.path.join(tempfile.gettempdir(), "gostartup_fe2_preview"))
    out = os.path.abspath(out)
    if out.startswith(os.path.abspath(ROOT) + os.sep) and not out.startswith(os.path.join(ROOT, "tests")):
        raise SystemExit("Write previews outside the repository (or under tests/).")
    os.makedirs(out, exist_ok=True)

    SKILLS, db_ok = load_skills()
    INSIGHTS = load_insights(db_ok)

    app = make_app()
    failures, written = [], []
    for name, url, user, template, ctx, check in scenarios():
        try:
            with app.test_request_context(url):
                g.user = user
                html = render_template(template, **ctx)
        except Exception:
            failures.append((name, traceback.format_exc()))
            print(f"FAIL {name:32s} exception")
            continue
        checker, problems = check_html(html)
        if check:
            problems += check(html, checker)
        path = os.path.join(out, f"{name}.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
        written.append((name, template))
        if problems:
            failures.append((name, "\n".join(problems)))
            print(f"FAIL {name:32s} {problems[0]}")
        else:
            print(f"ok   {name:32s} {template}")

    # FE-1's landing page uses the card macro without the match score.
    try:
        with app.test_request_context("/"):
            g.user = None
            html = render_template_string(
                '{% from "projects/_project_card.html" import project_card %}'
                '<div class="grid grid-auto">{% for p in featured %}'
                '{{ project_card(p, show_match=false) }}{% endfor %}</div>',
                featured=project_cards(student=True))
        if "match-score" in html or "project-card-matchbar" in html:
            failures.append(("card_show_match_false", "match score rendered with show_match=false"))
            print("FAIL card_show_match_false")
        else:
            print("ok   card_show_match_false          projects/_project_card.html")
    except Exception:
        failures.append(("card_show_match_false", traceback.format_exc()))

    # Static files for local viewing + an index page.
    static_out = os.path.join(out, "static")
    shutil.rmtree(static_out, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "app", "static"), static_out)
    links = "\n".join(f'<li><a href="{n}.html">{n}</a> <small>{t}</small></li>' for n, t in written)
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(f"<!DOCTYPE html><meta charset='utf-8'><title>FE-2 previews</title>"
                 f"<h1>FE-2 previews</h1><ul>{links}</ul>")

    print(f"\n{len(written)} pages written to {out}")
    if failures:
        print(f"\n{len(failures)} problem(s):")
        for name, detail in failures:
            print(f"--- {name}\n{detail}")
        sys.exit(1)
    print("All FE-2 templates rendered without problems.")


SKILLS = FALLBACK_SKILLS
INSIGHTS = ([], [])

if __name__ == "__main__":
    main()
