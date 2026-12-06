"""FE-1 render check: renders every FE-1 template with sample contexts that follow
docs/CONTRACT.md section 8 (for visitor / student / faculty), checks the HTML and
writes previews OUTSIDE the repository.

Run from the repository root:

    .venv/Scripts/python.exe tests/fe1_render.py [output_dir]

Default output dir: <system temp>/gostartup_fe1_preview (static files are copied
next to the pages so that `python -m http.server --directory <dir>` shows them
styled). Exit code 0 when every page renders and passes the checks.

Checks per page:
  * renders without exception; no undefined variable is printed;
  * every POST form contains the csrf_token hidden input;
  * every visible input / select / textarea has a label (or aria-label);
  * non-void tags are balanced; ids are unique; no "None" leaks into text or attributes;
  * page-specific expectations (navbar per user kind, unread badge, endpoints...).
Plus: every class of the CSS vocabulary (CONTRACT 7.6) is defined in style.css.
"""
import os
import re
import shutil
import sys
import tempfile
from datetime import date, timedelta
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import flash, g, render_template  # noqa: E402
from jinja2 import Undefined  # noqa: E402

from helpers import ROOT, make_app  # noqa: E402

TODAY = date.today()
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr"}
SVG_CHILDREN = {"path", "circle", "rect", "ellipse", "line", "polyline", "polygon", "stop"}

UNDEFINED_SEEN = []


class RecordingUndefined(Undefined):
    """Like the default Undefined (renders ''), but records every undefined value
    that is actually printed or iterated, which would be a template bug."""
    __slots__ = ()

    def __str__(self):
        UNDEFINED_SEEN.append(self._undefined_name or self._undefined_hint or "?")
        return ""

    def __iter__(self):
        UNDEFINED_SEEN.append(self._undefined_name or "?")
        return iter(())


# --------------------------------------------------------------------------
# Sample data (shapes and keys exactly as in CONTRACT.md)
# --------------------------------------------------------------------------

USERS = {
    "visitor": None,
    "student": {"kind": "student", "id": 168, "name": "Leo Silva", "email": "leo.silva@aui.ma"},
    "faculty": {"kind": "faculty", "id": 1, "name": "Dr. Amara Okafor", "email": "amara.okafor@aui.ma"},
}

SKILLS = [  # (skill_id, name, category, parent)
    (38, "Excel", "Business", None), (34, "Financial Modeling", "Business", None),
    (33, "Marketing", "Business", None), (12, "Public Speaking", "Communication", None),
    (32, "Technical Writing", "Communication", None), (18, "Data Engineering", "Data Science", None),
    (6, "Data Visualization", "Data Science", None), (25, "Deep Learning", "Data Science", "Machine Learning"),
    (5, "Machine Learning", "Data Science", None), (26, "Natural Language Processing", "Data Science", "Deep Learning"),
    (27, "Statistics", "Data Science", None), (24, "NoSQL Databases", "Databases", None),
    (3, "SQL Databases", "Databases", None), (37, "Figma", "Design", "UI/UX Design"),
    (20, "Graphic Design", "Design", None), (10, "UI/UX Design", "Design", None),
    (35, "Embedded Systems", "Hardware", None), (7, "Cloud Computing", "Infrastructure", None),
    (16, "Docker", "Infrastructure", None), (17, "Kubernetes", "Infrastructure", "Docker"),
    (29, "Linux Administration", "Infrastructure", None), (28, "Networking", "Infrastructure", None),
    (31, "Agile/Scrum", "Management", "Project Management"), (19, "Business Analysis", "Management", None),
    (40, "Product Management", "Management", None), (11, "Project Management", "Management", None),
    (21, "C++", "Programming", None), (22, "Go", "Programming", None),
    (2, "Java Programming", "Programming", None), (13, "JavaScript", "Programming", None),
    (1, "Python Programming", "Programming", None), (23, "TypeScript", "Programming", "JavaScript"),
    (8, "Cybersecurity", "Security", None), (39, "Penetration Testing", "Security", "Cybersecurity"),
    (36, "Blockchain", "Software Development", None), (30, "Git", "Software Development", None),
    (9, "Mobile Development", "Software Development", None), (15, "Node.js", "Software Development", "JavaScript"),
    (14, "React", "Software Development", "JavaScript"), (4, "Web Development", "Software Development", None),
]
ALL_SKILLS = [{"skill_id": i, "skill_name": n, "category": c, "parent_skill_name": p}
              for i, n, c, p in SKILLS]
SKILL_BY_ID = {s["skill_id"]: s for s in ALL_SKILLS}
PARENT_ID = {s["skill_name"]: s["skill_id"] for s in ALL_SKILLS}


def project(pid, title, status, ptype, days, skills, apps, sponsor=None, desc=None):
    sponsor_name, sponsor_type = sponsor if sponsor else (None, None)
    return {
        "project_id": pid, "title": title,
        "description": desc or ("Product prototype for a subscription mobile app that helps "
                                "students track and reduce their carbon footprint on campus."),
        "deadline": TODAY + timedelta(days=days), "status": status, "project_type": ptype,
        "creator_id": 821, "creator_name": "Yasmine Benali",
        "subtype_label": "TerraMesh Technologies" if ptype == "startup" else "CSC 3326 Database Systems",
        "sponsor_name": sponsor_name, "sponsor_type": sponsor_type,
        "required_skills": skills, "num_applications": apps,
        "match_score": None, "qualifies": None,
    }


FEATURED = [
    project(3, "CarbonMate AI", "open", "startup", 41,
            ["Project Management", "Public Speaking", "Business Analysis"], 12,
            ("Dr. Amara Okafor", "faculty")),
    project(17, "Campus Ride Share", "open", "student", 12,
            ["Mobile Development", "React", "SQL Databases", "Figma", "Git", "Node.js"], 10,
            ("TechNova Inc.", "organization"), "Carpooling app for students travelling between Ifrane and Fes."),
    project(42, "Atlas Study Bot", "open", "student", 1, ["Python Programming", "Natural Language Processing"], 9),
    project(55, "SoukLink Marketplace", "open", "startup", 0, ["Web Development", "Marketing"], 7,
            ("Atlas Ventures", "organization")),
    project(61, "Smart Greenhouse", "open", "student", 30, ["Embedded Systems", "Data Visualization"], 6),
    project(77, "Alumni Mentor Match", "open", "startup", 60, [], 4, None, None),
]

TOP_SKILLS = [{"skill_id": 3, "skill_name": "SQL Databases", "category": "Databases", "num_students": 250},
              {"skill_id": 1, "skill_name": "Python Programming", "category": "Programming", "num_students": 241},
              {"skill_id": 4, "skill_name": "Web Development", "category": "Software Development", "num_students": 230},
              {"skill_id": 13, "skill_name": "JavaScript", "category": "Programming", "num_students": 214},
              {"skill_id": 11, "skill_name": "Project Management", "category": "Management", "num_students": 198},
              {"skill_id": 5, "skill_name": "Machine Learning", "category": "Data Science", "num_students": 180},
              {"skill_id": 30, "skill_name": "Git", "category": "Software Development", "num_students": 176},
              {"skill_id": 12, "skill_name": "Public Speaking", "category": "Communication", "num_students": 1}]

STATS_INDEX = {"students": 1232, "faculty": 60, "organizations": 40, "projects": 320,
               "open_projects": 144, "skills": 40, "applications": 4014, "teams": 620}

DEMO_ACCOUNTS = [
    {"kind": "student", "name": "Leo Silva", "email": "leo.silva@aui.ma", "note": "7 skills, endorsed by faculty"},
    {"kind": "student", "name": "Yasmine Benali", "email": "yasmine.benali@aui.ma", "note": "Creator of 3 open projects"},
    {"kind": "student", "name": "Omar El Fassi", "email": "omar.elfassi@aui.ma", "note": "9 applications"},
    {"kind": "faculty", "name": "Dr. Amara Okafor", "email": "amara.okafor@aui.ma", "note": "Economics"},
    {"kind": "faculty", "name": "Dr. Karim Haddad", "email": "karim.haddad@aui.ma", "note": "Computer Science, 14 endorsements"},
]

STUDENT_168 = {"student_id": 168, "first_name": "Leo", "last_name": "Silva",
               "email": "leo.silva@aui.ma", "birth_date": date(2003, 8, 25)}


def skill_row(skill_id, level, endorsements=0, endorsed_by_me=None):
    s = SKILL_BY_ID[skill_id]
    row = {"skill_id": skill_id, "skill_name": s["skill_name"], "category": s["category"],
           "parent_skill_id": PARENT_ID.get(s["parent_skill_name"]),
           "parent_skill_name": s["parent_skill_name"],
           "proficiency": level, "endorsement_count": endorsements}
    if endorsed_by_me is not None:
        row["endorsed_by_me"] = endorsed_by_me
    return row


PROFILE_SKILLS = sorted([skill_row(3, 2, 1), skill_row(4, 3), skill_row(13, 2), skill_row(22, 3),
                         skill_row(37, 2), skill_row(39, 2), skill_row(40, 4, 2)],
                        key=lambda r: (r["category"], r["skill_name"]))
ENDORSEMENTS = [
    {"faculty_id": 1, "faculty_name": "Dr. Amara Okafor", "department": "Economics", "skill_id": 3,
     "skill_name": "SQL Databases", "endorsed_on": date(2026, 10, 24)},
    {"faculty_id": 7, "faculty_name": "Dr. Karim Haddad", "department": "Computer Science",
     "skill_id": 40, "skill_name": "Product Management", "endorsed_on": date(2026, 9, 2)},
]
INTERESTS = ["Data Science", "Deep Learning", "Leadership", "Machine Learning", "<script>alert(1)</script>"]


def pag(total, page, per_page):
    pages = max(1, -(-total // per_page))
    return {"page": page, "per_page": per_page, "total": total, "pages": pages,
            "offset": (page - 1) * per_page, "has_prev": page > 1, "has_next": page < pages,
            "prev_page": page - 1 if page > 1 else None, "next_page": page + 1 if page < pages else None}


def directory_students(filtered):
    names = [("Leo", "Silva"), ("Amina", "Tazi"), ("Youssef", "Alaoui"), ("Sara", "Bennani"),
             ("Mehdi", "Chraibi"), ("Lina", "Idrissi"), ("Hamza", "Berrada"), ("Nour", "El Amrani")]
    rows = []
    for i, (fn, ln) in enumerate(names):
        rows.append({"student_id": 168 + i, "first_name": fn, "last_name": ln, "name": f"{fn} {ln}",
                     "email": f"{fn.lower()}.{ln.lower().replace(' ', '')}@aui.ma",
                     "num_skills": 7 - i % 4, "endorsement_count": i % 3,
                     "top_skills": [] if i == 7 else [
                         {"skill_name": "Product Management", "proficiency": 4},
                         {"skill_name": "Go", "proficiency": 3},
                         {"skill_name": "Web Development", "proficiency": 3}][: 3 - i % 3],
                     "matched_proficiency": (5 - i % 3) if filtered else None})
    return rows


def catalog():
    stats = {5: (180, 3.1, 20), 25: (120, 2.8, 8), 26: (64, 2.4, 3), 3: (250, 3.0, 31)}
    cats = {}
    children = {}
    for s in ALL_SKILLS:
        children.setdefault(s["parent_skill_name"], []).append(s["skill_name"])

    def path_of(name):
        s = next(x for x in ALL_SKILLS if x["skill_name"] == name)
        return name if not s["parent_skill_name"] else path_of(s["parent_skill_name"]) + " > " + name

    for s in ALL_SKILLS:
        path = path_of(s["skill_name"])
        n, avg, op = stats.get(s["skill_id"], (40 + s["skill_id"] * 3, round(2 + (s["skill_id"] % 7) / 4, 1), s["skill_id"] % 9))
        if s["skill_id"] == 36:
            n, avg, op = 0, None, 0
        cats.setdefault(s["category"], []).append({
            "skill_id": s["skill_id"], "skill_name": s["skill_name"], "category": s["category"],
            "parent_skill_id": PARENT_ID.get(s["parent_skill_name"]),
            "parent_skill_name": s["parent_skill_name"], "depth": path.count(" > "),
            "path": path, "num_students": n, "avg_proficiency": avg, "num_open_projects": op})
    categories = [{"category": c, "skills": sorted(v, key=lambda r: r["path"])}
                  for c, v in sorted(cats.items())]
    totals = {"skills": 40, "categories": len(categories), "root_skills": 31, "sub_skills": 9}
    return categories, totals


def notifications(unread_only=False):
    rows = [
        {"notif_no": 31, "type": "application", "content": "Your application to CarbonMate AI is under review.",
         "is_read": False, "created_at": TODAY, "related_project_id": 3, "project_title": "CarbonMate AI"},
        {"notif_no": 30, "type": "match", "content": "Open project Campus Ride Share matches your skill profile.",
         "is_read": False, "created_at": TODAY - timedelta(days=1), "related_project_id": 17,
         "project_title": "Campus Ride Share"},
        {"notif_no": 29, "type": "system", "content": "Dr. Amara Okafor endorsed your SQL Databases skill.",
         "is_read": False, "created_at": TODAY - timedelta(days=3), "related_project_id": None,
         "project_title": None},
        {"notif_no": 28, "type": "team", "content": "You joined team Chatbot Core Team.",
         "is_read": True, "created_at": TODAY - timedelta(days=12), "related_project_id": 12,
         "project_title": "Study Chatbot"},
        {"notif_no": 27, "type": "match", "content": None,
         "is_read": True, "created_at": TODAY - timedelta(days=45), "related_project_id": 42,
         "project_title": "Atlas Study Bot"},
        {"notif_no": 26, "type": "system", "content": 'New application from Tahir Ye to "Campus Ride Share".',
         "is_read": True, "created_at": TODAY - timedelta(days=50), "related_project_id": None,
         "project_title": None},
    ]
    return [r for r in rows if not r["is_read"]] if unread_only else rows


VIEW_BASE = {
    "student": STUDENT_168,
    "interests": INTERESTS[:4],
    "endorsements": ENDORSEMENTS,
    "created_projects": [{"project_id": 3, "title": "CarbonMate AI", "status": "open",
                          "project_type": "startup", "deadline": date(2027, 1, 15)},
                         {"project_id": 2, "title": "Old Archive", "status": "completed",
                          "project_type": "student", "deadline": date(2026, 5, 1)}],
    "memberships": [{"project_id": 12, "title": "Study Chatbot", "project_status": "in_progress",
                     "team_no": 1, "team_name": "Chatbot Core Team", "role": "Developer",
                     "joined_at": date(2026, 3, 2)}],
}


def view_ctx(**over):
    ctx = dict(VIEW_BASE)
    ctx.update({"skills": [dict(r, endorsed_by_me=(r["skill_id"] == 3)) for r in PROFILE_SKILLS],
                "is_self": False, "can_endorse": False, "endorsable_skills": []})
    ctx.update(over)
    return ctx


def cases():
    categories, totals = catalog()
    profile_ctx = {"student": STUDENT_168, "skills": PROFILE_SKILLS, "interests": INTERESTS,
                   "endorsements": ENDORSEMENTS, "all_skills": ALL_SKILLS,
                   "stats": {"created_projects": 0, "teams": 1, "applications": 5, "endorsements": 2}}
    return [
        # name, template, user, url, context, flashes
        ("index", "index.html", "visitor", "/",
         {"stats": STATS_INDEX, "featured": FEATURED, "top_skills": TOP_SKILLS},
         [("You have been signed out.", "info")]),
        ("index_empty", "index.html", "visitor", "/",
         {"stats": dict.fromkeys(STATS_INDEX, 0), "featured": [], "top_skills": []}, []),
        ("login", "auth/login.html", "visitor", "/login",
         {"form": {"email": "", "kind": "student", "next": "/dashboard"}, "errors": {},
          "demo_accounts": DEMO_ACCOUNTS}, [("Please sign in to continue.", "warning")]),
        ("login_error", "auth/login.html", "visitor", "/login",
         {"form": {"email": "nobody@aui.ma", "kind": "faculty", "next": ""},
          "errors": {"email": "No account found for this email address."}, "demo_accounts": []}, []),
        ("register", "auth/register.html", "visitor", "/register",
         {"form": {"first_name": "", "last_name": "", "email": "", "birth_date": ""}, "errors": {}}, []),
        ("register_errors", "auth/register.html", "visitor", "/register",
         {"form": {"first_name": "", "last_name": "X" * 31, "email": "leo@gmail.com", "birth_date": "2020-01-01"},
          "errors": {"first_name": "First name is required.",
                     "last_name": "Last name must be at most 30 characters.",
                     "email": "Use your AUI email address (name@aui.ma).",
                     "birth_date": "Enter a valid birth date (you must be at least 15 years old)."}}, []),
        ("profile", "students/profile.html", "student", "/profile", profile_ctx,
         [("Skill updated: SQL Databases is now Advanced. You now match 3 more open projects.", "success"),
          ("This skill is not in your profile.", "warning")]),
        ("profile_empty", "students/profile.html", "student", "/profile",
         dict(profile_ctx, skills=[], interests=[], endorsements=[],
              student=dict(STUDENT_168, birth_date=None),
              stats={"created_projects": 0, "teams": 0, "applications": 0, "endorsements": 0}),
         [("Welcome to GoStartup, Leo! Add your skills so we can match you with projects.", "success")]),
        ("directory_skill", "students/directory.html", "faculty", "/students?skill_id=3&min_proficiency=3",
         {"students": directory_students(True), "filters": {"q": "", "skill_id": 3, "min_proficiency": 3},
          "selected_skill": {"skill_id": 3, "skill_name": "SQL Databases"}, "all_skills": ALL_SKILLS,
          "pagination": pag(87, 1, 20), "params": {"skill_id": 3, "min_proficiency": 3}}, []),
        ("directory", "students/directory.html", "student", "/students?page=7",
         {"students": directory_students(False), "filters": {"q": "", "skill_id": None, "min_proficiency": 1},
          "selected_skill": None, "all_skills": ALL_SKILLS, "pagination": pag(1232, 7, 20), "params": {}}, []),
        ("directory_empty", "students/directory.html", "student", "/students?q=zzz",
         {"students": [], "filters": {"q": "zzz", "skill_id": None, "min_proficiency": 1},
          "selected_skill": None, "all_skills": ALL_SKILLS, "pagination": pag(0, 1, 20),
          "params": {"q": "zzz"}}, []),
        ("view_faculty", "students/view.html", "faculty", "/students/168",
         view_ctx(can_endorse=True, endorsable_skills=[
             {"skill_id": 4, "skill_name": "Web Development", "proficiency": 3},
             {"skill_id": 40, "skill_name": "Product Management", "proficiency": 4}]),
         [("You endorsed Leo Silva's SQL Databases skill.", "success")]),
        ("view_faculty_done", "students/view.html", "faculty", "/students/168",
         view_ctx(can_endorse=True, endorsable_skills=[]), [("You have already endorsed this skill.", "warning")]),
        ("view_self", "students/view.html", "student", "/students/168",
         view_ctx(is_self=True, skills=PROFILE_SKILLS and [dict(r, endorsed_by_me=False) for r in PROFILE_SKILLS]), []),
        ("view_empty", "students/view.html", "student", "/students/999",
         view_ctx(student=dict(STUDENT_168, student_id=999, first_name="Nadia", last_name="Ouazzani"),
                  skills=[], interests=[], endorsements=[], created_projects=[], memberships=[]), []),
        ("notifications", "notifications/list.html", "student", "/notifications",
         {"notifications": notifications(), "filter": "all", "counts": {"all": 31, "unread": 3},
          "pagination": pag(31, 1, 20), "params": {}, "unread_count": 12},
         [("4 notifications marked as read.", "success")]),
        ("notifications_unread", "notifications/list.html", "student", "/notifications?filter=unread",
         {"notifications": notifications(True), "filter": "unread", "counts": {"all": 31, "unread": 3},
          "pagination": pag(3, 1, 20), "params": {"filter": "unread"}}, []),
        ("notifications_empty", "notifications/list.html", "student", "/notifications",
         {"notifications": [], "filter": "all", "counts": {"all": 0, "unread": 0},
          "pagination": pag(0, 1, 20), "params": {}}, []),
        ("notifications_unread_empty", "notifications/list.html", "student", "/notifications?filter=unread",
         {"notifications": [], "filter": "unread", "counts": {"all": 12, "unread": 0},
          "pagination": pag(0, 1, 20), "params": {"filter": "unread"}},
         [("You have no unread notifications.", "info")]),
        ("skills", "skills/catalog.html", "visitor", "/skills",
         {"categories": categories, "totals": totals}, []),
        ("skills_student", "skills/catalog.html", "student", "/skills",
         {"categories": categories, "totals": totals}, []),
        ("error_404", "errors/error.html", "visitor", "/no-such-page",
         {"code": 404, "title": "Page not found",
          "message": "The page you are looking for does not exist or was moved."}, []),
        ("error_403", "errors/error.html", "student", "/students/1/endorse",
         {"code": 403, "title": "Access denied", "message": "This action is only available to faculty members."}, []),
        ("error_500", "errors/error.html", "faculty", "/dashboard",
         {"code": 500, "title": "Something went wrong",
          "message": "An unexpected error occurred on our side. Please try again later."}, []),
    ]


# --------------------------------------------------------------------------
# HTML checks
# --------------------------------------------------------------------------

class Checker(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problems = []
        self.stack = []
        self.ids = {}
        self.label_for = set()
        self.label_depth = 0
        self.controls = []        # (tag, attrs, inside_label)
        self.form = None          # current form attrs + csrf flag
        self.forms = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for k, v in attrs:
            if v is not None and re.search(r"\bNone\b", v):
                self.problems.append(f'attribute {k}="{v}" on <{tag}> contains None')
        if "id" in a:
            self.ids[a["id"]] = self.ids.get(a["id"], 0) + 1
        if tag == "label":
            self.label_depth += 1
            if a.get("for"):
                self.label_for.add(a["for"])
        if tag == "form":
            if self.form is not None:
                self.problems.append("nested <form>")
            self.form = {"attrs": a, "csrf": False}
        if tag == "input" and a.get("name") == "csrf_token" and a.get("type") == "hidden":
            if self.form is not None:
                self.form["csrf"] = True
            if not a.get("value"):
                self.problems.append("empty csrf_token value")
        if tag in ("input", "select", "textarea"):
            if not (tag == "input" and a.get("type") in ("hidden", "submit", "button", "reset", "image")):
                self.controls.append((tag, a, self.label_depth > 0))
        if tag == "img" and "alt" not in a:
            self.problems.append(f"<img src={a.get('src')}> without alt")
        if tag == "a" and not a.get("href"):
            self.problems.append("<a> without href")
        if tag not in VOID and tag not in SVG_CHILDREN:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        # <path .../> etc.: no stack push
        a = dict(attrs)
        if "id" in a:
            self.ids[a["id"]] = self.ids.get(a["id"], 0) + 1

    def handle_endtag(self, tag):
        if tag in VOID or tag in SVG_CHILDREN:
            return
        if tag == "label":
            self.label_depth -= 1
        if tag == "form" and self.form is not None:
            self.forms.append(self.form)
            self.form = None
        if not self.stack:
            self.problems.append(f"unexpected </{tag}>")
            return
        if self.stack[-1] != tag:
            self.problems.append(f"</{tag}> closes <{self.stack[-1]}> (open: {self.stack[-5:]})")
            if tag in self.stack:
                while self.stack and self.stack[-1] != tag:
                    self.stack.pop()
                self.stack.pop()
            return
        self.stack.pop()

    def handle_data(self, data):
        if re.search(r"\bNone\b", data):
            self.problems.append(f"text contains None: {data.strip()[:80]!r}")

    def finish(self):
        if self.stack:
            self.problems.append(f"unclosed tags: {self.stack}")
        for i, n in self.ids.items():
            if n > 1:
                self.problems.append(f'duplicate id "{i}" ({n}x)')
        for f in self.forms:
            if f["attrs"].get("method", "get").lower() == "post" and not f["csrf"]:
                self.problems.append(f"POST form to {f['attrs'].get('action')} without csrf_token")
            if not f["attrs"].get("action"):
                self.problems.append("form without action")
        for tag, a, in_label in self.controls:
            labelled = in_label or a.get("aria-label") or a.get("aria-labelledby") or (
                a.get("id") and a["id"] in self.label_for)
            if not labelled:
                self.problems.append(f"<{tag} name={a.get('name')}> has no label")
        return self.problems


def page_expectations(name, user, html):
    """Extra assertions per page; returns a list of problems."""
    p = []

    def need(snippet, why):
        if snippet not in html:
            p.append(f"missing {why}: {snippet!r}")

    def refuse(snippet, why):
        if snippet in html:
            p.append(f"unexpected {why}: {snippet!r}")

    need('<meta name="csrf-token" content="', "csrf meta")
    need("/static/css/style.css", "style.css")
    need("/static/js/app.js", "app.js")
    if html.index("/static/css/style.css") > html.index("/static/css/projects.css"):
        p.append("style.css must come before projects.css")
    need('<header class="app-band navbar', "color band header")
    need('class="band-title"', "band title")
    need('class="tabbar"', "phone tab bar")
    need('id="nav-drawer"', "nav drawer")
    need("nav-toggle", "drawer toggle")
    if html.count("<h1") != 1:
        p.append(f"expected exactly one <h1>, found {html.count('<h1')}")
    if user == "visitor":
        need('href="/login"', "sign in link")
        need('href="/register"', "register link")
        refuse('id="nav-unread-badge"', "badge for visitor")
        refuse('action="/logout"', "sign out for visitor")
    else:
        need('action="/logout"', "sign out form")
        need('href="/dashboard"', "dashboard link")
        need('href="/students"', "students link")
    if user == "student":
        need('id="nav-unread-badge"', "unread badge")
        need('data-url="/api/notifications/unread-count"', "badge data-url")
        need('href="/projects/new"', "new project button")
        need('href="/applications"', "my applications link")
        need('href="/profile"', "profile link")
        need('href="/notifications"', "bell link")
    else:
        refuse('id="nav-unread-badge"', "badge for non-student")
    if user == "faculty":
        need('class="badge badge-faculty">Faculty</span>', "faculty badge")
        refuse('href="/projects/new"', "new project for faculty")

    if name == "index":
        if not re.search(r'<article class="[^"]*\bcard\b[^"]*\bproject-card\b', html):
            p.append("missing FE-2 project cards (article.card.project-card)")
        need('href="/projects?skill_id=3"', "top skill link")
        need("1,232", "formatted stat")
    if name.startswith("login"):
        need('name="kind" value="faculty"', "faculty radio")
        need("No password is required in this prototype", "prototype note")
    if name == "login":
        need('value="leo.silva@aui.ma"', "demo account form")
    if name == "login_error":
        need("No account found for this email address.", "email error")
        need('value="faculty" checked', "kind kept")
    if name == "register_errors":
        for msg in ("First name is required.", "Use your AUI email address (name@aui.ma)."):
            need(msg, "field error")
        need('value="leo@gmail.com"', "kept value")
    if name == "profile":
        need('id="info"', "#info")
        need('id="skills"', "#skills")
        need('id="interests"', "#interests")
        need('id="endorsements"', "#endorsements")
        need('action="/profile/skills/3/delete"', "remove skill form")
        need('data-confirm="Remove this skill? Its endorsements will be removed too."', "confirm")
        need("data-autosubmit", "autosubmit select")
        need('action="/profile/interests/delete"', "remove interest form")
        need("&lt;script&gt;", "escaped interest")
        refuse("<script>alert", "unescaped user text")
        need("Sub-skill of UI/UX Design", "parent skill")
        need('<option value="3">SQL Databases - in your profile</option>', "listed marker")
    if name == "directory_skill":
        need('href="/students?page=2&amp;skill_id=3&amp;min_proficiency=3"', "pagination with params")
        need('<option value="3" selected>', "skill kept")
    if name == "directory":
        need('class="page-link active" href="/students?page=7"', "current page")
        need('href="/students?page=1"', "first page")
        need('href="/students?page=62"', "last page")
        need("page-ellipsis", "ellipsis")
    if name == "view_faculty":
        need('action="/students/168/endorse"', "endorse form")
        need("Endorsed by you", "endorsed mark")
    if name == "view_self":
        need("Edit my profile", "edit link")
        refuse('action="/students/168/endorse"', "endorse form for student")
    if name == "notifications":
        need('action="/notifications/read-all"', "mark all")
        need('action="/notifications/31/read"', "mark read")
        need('name="next" value="/projects/3"', "next to project")
        need('href="/projects/12"', "plain project link for read item")
        need('name="next" value="/notifications"', "mark as read next")
        need(">Notification</span>", "content fallback")
        need("notif-item is-unread", "unread highlight")
        need('aria-hidden="true">9+</span>', "badge shows 9+ above 9")
    if name == "notifications_empty":
        refuse('action="/notifications/read-all"', "mark all without unread")
    if name.startswith("skills"):
        need("--depth: 2", "depth indentation")
        need('href="/projects?skill_id=26"', "projects link")
        if user == "visitor":
            refuse('href="/students?skill_id=', "students link for visitor")
        else:
            need('href="/students?skill_id=26"', "students link")
    if name.startswith("error"):
        need("data-back", "go back button")
        need('href="/"', "home link")
    return p


VOCABULARY = """
container container-narrow main footer page-header page-title page-subtitle page-actions section
section-title section-header grid grid-2 grid-3 grid-4 grid-auto layout-sidebar layout-main layout-aside
flex flex-between flex-center flex-wrap flex-col gap-1 gap-2 gap-3 gap-4 mt-0 mt-1 mt-2 mt-3 mt-4
mb-0 mb-1 mb-2 mb-3 mb-4 text-center text-right w-100 is-hidden sr-only
navbar navbar-inner navbar-brand navbar-links nav-link active navbar-right nav-toggle nav-open nav-user notif-bell
card card-header card-title card-subtitle card-body card-footer card-hover card-link card-flat
btn btn-primary btn-secondary btn-outline btn-ghost btn-success btn-danger btn-warning btn-link btn-sm btn-lg
btn-block btn-group disabled inline-form
badge badge-open badge-in_progress badge-completed badge-pending badge-accepted badge-rejected badge-student
badge-startup badge-match badge-application badge-team badge-system badge-faculty badge-organization
badge-neutral badge-primary badge-success badge-warning badge-danger badge-info badge-mandatory badge-optional
badge-count
table-wrap table table-compact num table-actions is-muted
form form-group form-label required form-control form-hint form-error has-error form-row form-check
form-actions filter-bar filter-group
flash-container alert alert-success alert-danger alert-warning alert-info alert-close
chip-list chip chip-skill chip-interest chip-met chip-unmet chip-level chip-remove
proficiency dot filled proficiency-label meter meter-fill match-score score-high score-mid score-low score-none
match-score-lg
stats-grid stat-card stat-value stat-label
tabs tab tab-count
list list-item unread list-item-main list-item-meta list-item-actions
empty-state
text-muted text-small text-strong text-success text-danger text-warning truncate clamp-2 clamp-3
avatar avatar-sm avatar-lg
hero hero-title hero-text hero-actions
code-block details kbd
pagination page-link page-ellipsis
meta-list
app-band app-band__bar app-band__hero app-band--curved app-band--tall band-brand band-title band-actions
app-main overlap tabbar tabbar__item nav-drawer modal modal__sheet
greeting greeting__hello greeting__name greeting__meta story-row story story__ring story__label
hero-card pill-label pill-tag round-icon-btn big-number big-number__unit btn-dark quick-actions quick-action
section-head section-sub see-all seg-progress list-card list-card__icon list-card__body list-card__title
list-card__sub chev list-group list-group__item icon-circle icon-circle--brand icon-circle--orange
icon-circle--blue icon-circle--pink icon-circle--slate icon-circle--green action-tile action-tile--brand
action-tile--blue action-tile--pink action-tile--orange grid-tile grid-tile--brand grid-tile--orange
grid-tile--blue grid-tile--pink grid-tile--slate segmented segmented__item is-active chip-filter search-pill
pct-pill pct-pill--brand pct-pill--danger pct-pill--warning pct-pill--success bar bar__fill menu-list
menu-list__item menu-list__icon menu-list__item--danger avatar-xl avatar-edit plus-squircle status-dot
status-dot--open status-dot--closed status-dot--pending muted
""".split()


def check_css():
    css = open(os.path.join(ROOT, "app", "static", "css", "style.css"), encoding="utf-8").read()
    missing = [c for c in VOCABULARY if not re.search(r"\." + re.escape(c) + r"(?![\w-])", css)]
    reserved = [c for c in re.findall(r"\.((?:project|req|team|app|dash|insight|bar)-[\w-]+)", css)
                if not c.startswith(("app-band", "app-main"))]   # shell names mandated by DESIGN.md
    tokens = ["--color-primary-600", "--color-primary-700", "--color-primary-50", "--color-primary-100",
              "--color-ink", "--color-canvas", "--color-chip", "--radius-md", "--radius-xl",
              "--shadow-card", "--shadow-float",
              "--color-primary", "--color-primary-dark", "--color-primary-light", "--color-accent",
              "--color-accent-light", "--color-success", "--color-success-light", "--color-warning",
              "--color-warning-light", "--color-danger", "--color-danger-light", "--color-info",
              "--color-info-light", "--color-text", "--color-muted", "--color-border", "--color-bg",
              "--color-surface", "--color-surface-alt", "--radius-sm", "--radius", "--radius-lg",
              "--radius-pill", "--shadow-sm", "--shadow", "--shadow-lg", "--space-1", "--space-8",
              "--font-sans", "--font-mono", "--container", "--container-narrow", "--navbar-height"]
    missing_tokens = [t for t in tokens if not re.search(re.escape(t) + r"\s*:", css)]
    return missing, reserved, missing_tokens


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
        "FE1_PREVIEW_DIR", os.path.join(tempfile.gettempdir(), "gostartup_fe1_preview"))
    out = os.path.abspath(out)
    if out.lower().startswith(os.path.abspath(ROOT).lower() + os.sep) and \
            not out.lower().startswith(os.path.join(ROOT, "tests").lower()):
        raise SystemExit("Write previews outside the repository (or under tests/).")
    os.makedirs(out, exist_ok=True)
    shutil.copytree(os.path.join(ROOT, "app", "static"), os.path.join(out, "static"), dirs_exist_ok=True)

    app = make_app()
    app.jinja_env.undefined = RecordingUndefined
    failures = 0
    index_links = []
    for name, template, user, url, ctx, flashes in cases():
        UNDEFINED_SEEN.clear()
        problems = []
        try:
            with app.test_request_context(url):
                g.user = USERS[user]
                for message, category in flashes:
                    flash(message, category)
                html = render_template(template, **{"unread_count": 4 if user == "student" else 0, **ctx})
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL  {name:28s} {template} [{user}] raised {type(exc).__name__}: {exc}")
            continue
        checker = Checker()
        checker.feed(html)
        problems += checker.finish()
        problems += page_expectations(name, user, html)
        if UNDEFINED_SEEN:
            problems.append(f"undefined values printed: {sorted(set(UNDEFINED_SEEN))}")
        fname = f"{name}.html"
        with open(os.path.join(out, fname), "w", encoding="utf-8") as fh:
            fh.write(html)
        index_links.append(f'<li><a href="{fname}">{name}</a> - {template} [{user}]</li>')
        status = "ok  " if not problems else "FAIL"
        print(f"{status}  {name:28s} {template} [{user}] {len(html):,} bytes")
        for prob in problems:
            print(f"        - {prob}")
        failures += bool(problems)

    with open(os.path.join(out, "index_of_previews.html"), "w", encoding="utf-8") as fh:
        fh.write("<!DOCTYPE html><meta charset='utf-8'><title>FE-1 previews</title><ul>"
                 + "".join(index_links) + "</ul>")

    missing, reserved, missing_tokens = check_css()
    print()
    print(f"CSS vocabulary: {len(VOCABULARY) - len(missing)}/{len(VOCABULARY)} classes defined"
          + (f"; MISSING: {missing}" if missing else ""))
    if reserved:
        print(f"CSS uses FE-2 reserved prefixes: {sorted(set(reserved))}")
    if missing_tokens:
        print(f"CSS tokens missing: {missing_tokens}")
    failures += bool(missing) + bool(reserved) + bool(missing_tokens)

    print(f"\nPreviews written to {out}")
    print("RESULT:", "OK" if not failures else f"{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
