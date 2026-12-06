"""projects blueprint: browse/search, details, create/edit, and the owner's
management page (applications and teams).

Owner: BE-2. Contract: docs/CONTRACT.md section 8.6.
"""
import re
from datetime import date

import psycopg
from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, url_for)
from psycopg import errors

from app.db import (error_message, execute, execute_many, next_id, query_all, query_one,
                    query_value, transaction)
from app.security import current_student_id, is_student, student_required
from app.utils import (clean_params, clean_text, get_page, paginate, parse_date,
                       parse_int)

bp = Blueprint("projects", __name__)


STATUSES = ["open", "in_progress", "completed"]
PROJECT_TYPES = ("student", "startup")
APPLICATION_FILTERS = ("all", "pending", "accepted", "rejected")
MAX_REQUIREMENTS = 10
DEFAULT_ROLE = "Member"
LEAD_ROLE = "Project Lead"
REQ_KEY = re.compile(r"^req-(\d+)-skill_id$")

EDIT_DENIED = "Only the project owner can edit this project."
MANAGE_DENIED = "Only the project owner can manage this project."

# Fixed ORDER BY fragments for the project list (never built from user input).
ORDER_BY = {
    "newest": "p.project_id DESC",
    "deadline": "p.deadline ASC, p.project_id DESC",
    "match": "match_score DESC NULLS LAST, p.deadline ASC, p.project_id DESC",
}


# --------------------------------------------------------------------------
# Project cards (shared with the main blueprint: landing page and dashboard)
# --------------------------------------------------------------------------

# One row per project in the shape of CONTRACT.md section 6.2. The required
# skills (array_agg) and the number of applications are computed once for all
# projects in grouped sub-queries instead of one query per card. The match
# functions are STRICT: a NULL viewer (visitor, faculty) gives NULL.
CARD_SQL = """
SELECT p.project_id, p.title, p.description, p.deadline, p.status, p.project_type,
       p.creator_id, s.first_name || ' ' || s.last_name AS creator_name,
       COALESCE(sp.course_name, su.company_name) AS subtype_label,
       COALESCE(f.faculty_name, o.org_name) AS sponsor_name, spn.sponsor_type,
       COALESCE(rq.skill_names, ARRAY[]::varchar[]) AS required_skills,
       COALESCE(ac.cnt, 0)::int AS num_applications,
       project_match_score(%(viewer)s::int, p.project_id)::int AS match_score,
       student_qualifies(%(viewer)s::int, p.project_id) AS qualifies
FROM project AS p
JOIN student AS s ON s.student_id = p.creator_id
LEFT OUTER JOIN student_project AS sp ON sp.project_id = p.project_id
LEFT OUTER JOIN startup_project AS su ON su.project_id = p.project_id
LEFT OUTER JOIN sponsor AS spn ON spn.sponsor_id = p.sponsor_id
LEFT OUTER JOIN faculty AS f ON f.sponsor_id = p.sponsor_id
LEFT OUTER JOIN organization AS o ON o.sponsor_id = p.sponsor_id
LEFT OUTER JOIN (SELECT pr.project_id,
                        array_agg(sk.skill_name ORDER BY pr.is_mandatory DESC, sk.skill_name)
                          AS skill_names
                 FROM project_requirement AS pr
                 JOIN skill AS sk ON sk.skill_id = pr.skill_id
                 GROUP BY pr.project_id) AS rq ON rq.project_id = p.project_id
LEFT OUTER JOIN (SELECT a.project_id, COUNT(*) AS cnt
                 FROM application AS a
                 GROUP BY a.project_id) AS ac ON ac.project_id = p.project_id
"""


def fetch_project_cards(viewer, where="TRUE", params=None, order_by=ORDER_BY["newest"],
                        limit=None, offset=0):
    """Project card dicts (section 6.2).

    ``where`` and ``order_by`` are fixed SQL fragments written in this code
    base (they may only reference the alias ``p`` and the output columns);
    every value goes through ``params`` (named ``%(name)s`` placeholders).
    ``viewer`` is the student id or None.
    """
    args = {"viewer": viewer}
    args.update(params or {})
    query = CARD_SQL + "WHERE " + where + "\nORDER BY " + order_by
    if limit is not None:
        query += "\nLIMIT %(limit)s OFFSET %(offset)s"
        args["limit"] = limit
        args["offset"] = offset
    return query_all(query, args)


# --------------------------------------------------------------------------
# Shared lookups
# --------------------------------------------------------------------------

def load_all_skills():
    """Skill options for selects (section 6.3)."""
    return query_all(
        "SELECT sk.skill_id, sk.skill_name, sk.category, ps.skill_name AS parent_skill_name "
        "FROM skill AS sk "
        "LEFT OUTER JOIN skill AS ps ON ps.skill_id = sk.parent_skill_id "
        "ORDER BY sk.category, sk.skill_name")


def _load_sponsors():
    """Sponsor options grouped by type, each list ordered by name."""
    faculty = query_all(
        "SELECT f.sponsor_id, f.faculty_name AS name, f.department AS detail "
        "FROM faculty AS f ORDER BY f.faculty_name, f.sponsor_id")
    organizations = query_all(
        "SELECT o.sponsor_id, o.org_name AS name, o.org_type AS detail "
        "FROM organization AS o ORDER BY o.org_name, o.sponsor_id")
    return {"faculty": faculty, "organization": organizations}


def _load_teams(project_id, with_email=False):
    """Teams of a project with their members (creator first, then joined_at,
    name). Built from one flat query."""
    rows = query_all(
        "SELECT t.team_no, t.team_name, m.student_id, "
        "       s.first_name || ' ' || s.last_name AS name, s.email, m.role, m.joined_at, "
        "       (m.student_id = p.creator_id) AS is_creator "
        "FROM team AS t "
        "JOIN project AS p ON p.project_id = t.project_id "
        "LEFT OUTER JOIN membership AS m ON m.project_id = t.project_id "
        "                              AND m.team_no = t.team_no "
        "LEFT OUTER JOIN student AS s ON s.student_id = m.student_id "
        "WHERE t.project_id = %s "
        "ORDER BY t.team_no, (m.student_id = p.creator_id) DESC NULLS LAST, "
        "         m.joined_at, s.first_name, s.last_name, m.student_id",
        (project_id,))
    teams = []
    by_no = {}
    for row in rows:
        team = by_no.get(row["team_no"])
        if team is None:
            team = {"team_no": row["team_no"], "team_name": row["team_name"],
                    "size": 0, "members": []}
            by_no[row["team_no"]] = team
            teams.append(team)
        if row["student_id"] is None:      # team without members
            continue
        member = {"student_id": row["student_id"], "name": row["name"]}
        if with_email:
            member["email"] = row["email"]
        member.update({"role": row["role"], "joined_at": row["joined_at"],
                       "is_creator": bool(row["is_creator"])})
        team["members"].append(member)
        team["size"] += 1
    return teams


def _application_counts(project_id):
    row = query_one(
        "SELECT COUNT(*)::int AS total, "
        "       COUNT(*) FILTER (WHERE a.status = 'pending')::int AS pending, "
        "       COUNT(*) FILTER (WHERE a.status = 'accepted')::int AS accepted, "
        "       COUNT(*) FILTER (WHERE a.status = 'rejected')::int AS rejected "
        "FROM application AS a WHERE a.project_id = %s",
        (project_id,))
    return dict(row)


def _match_notification_count(project_id):
    return query_value(
        "SELECT COUNT(*) FROM notification "
        "WHERE type = 'match' AND related_project_id = %s",
        (project_id,), default=0)


def _owned_project(project_id, denied_message):
    """The project row if the signed-in student created it; 404 / 403 otherwise."""
    project = query_one(
        "SELECT p.project_id, p.title, p.description, p.deadline, p.status, p.project_type, "
        "       p.creator_id, p.sponsor_id, sp.course_name, su.company_name, "
        "       COALESCE(sp.course_name, su.company_name) AS subtype_label "
        "FROM project AS p "
        "LEFT OUTER JOIN student_project AS sp ON sp.project_id = p.project_id "
        "LEFT OUTER JOIN startup_project AS su ON su.project_id = p.project_id "
        "WHERE p.project_id = %s",
        (project_id,))
    if project is None:
        abort(404)
    if project["creator_id"] != current_student_id():
        abort(403, description=denied_message)
    return project


def _like_pattern(text):
    """ILIKE pattern for a substring search (the user's % and _ are literal)."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _notified_text(count, more=False):
    """'1 matching student was notified.' / '23 more matching students were notified.'"""
    extra = "more " if more else ""
    if count == 1:
        return f"1 {extra}matching student was notified."
    return f"{count} {extra}matching students were notified."


class _NotPending(Exception):
    """The application changed status between the check and the update."""


# --------------------------------------------------------------------------
# 8.6.1 List / search
# --------------------------------------------------------------------------

# Endpoint "projects.list". The function is not named list() so that the
# built-in list() stays usable in this module.
@bp.route("/projects", endpoint="list")
def list_projects():
    """GET /projects - search/filter/sort, 12 per page. Template
    projects/list.html. Contract 8.6.1."""
    student_viewer = is_student()
    viewer = current_student_id()

    q = clean_text(request.args.get("q"))
    skill_id = parse_int(request.args.get("skill_id"), min_value=1)
    project_type = request.args.get("project_type", "")
    if project_type not in PROJECT_TYPES:
        project_type = ""
    status = request.args.get("status", "open")
    if status not in STATUSES and status != "all":
        status = "open"
    matching = student_viewer and request.args.get("matching") == "1"
    sort = request.args.get("sort", "newest")
    if sort not in ORDER_BY or (sort == "match" and not student_viewer):
        sort = "newest"

    # WHERE clause assembled from fixed fragments; values are parameters.
    conditions = []
    params = {"viewer": viewer}
    if q:
        conditions.append("(p.title ILIKE %(q)s OR p.description ILIKE %(q)s)")
        params["q"] = _like_pattern(q)
    if skill_id is not None:
        conditions.append("EXISTS (SELECT 1 FROM project_requirement AS r "
                          "WHERE r.project_id = p.project_id AND r.skill_id = %(skill_id)s)")
        params["skill_id"] = skill_id
    if project_type:
        conditions.append("p.project_type = %(project_type)s")
        params["project_type"] = project_type
    if status != "all":
        conditions.append("p.status = %(status)s")
        params["status"] = status
    if matching:
        conditions.append("student_qualifies(%(viewer)s::int, p.project_id)")
    where = " AND ".join(conditions) if conditions else "TRUE"

    total = query_value("SELECT COUNT(*) FROM project AS p WHERE " + where, params, default=0)
    pagination = paginate(total, get_page(), current_app.config["PROJECTS_PER_PAGE"])
    projects = fetch_project_cards(viewer, where, params, ORDER_BY[sort],
                                   limit=pagination["per_page"], offset=pagination["offset"])

    filters = {"q": q, "skill_id": skill_id, "project_type": project_type, "status": status,
               "matching": matching, "sort": sort}
    return render_template(
        "projects/list.html",
        projects=projects,
        filters=filters,
        all_skills=load_all_skills(),
        is_student=student_viewer,
        pagination=pagination,
        params=clean_params(q=q, skill_id=skill_id, project_type=project_type,
                            status=status, matching=1 if matching else None,
                            sort=sort if sort != "newest" else None),
    )


# --------------------------------------------------------------------------
# 8.6.2 Detail
# --------------------------------------------------------------------------

@bp.route("/projects/<int:project_id>")
def detail(project_id):
    """GET /projects/<project_id> - template projects/detail.html.
    Contract 8.6.2."""
    project = query_one(
        "SELECT p.project_id, p.title, p.description, p.deadline, p.status, p.project_type, "
        "       p.creator_id, s.first_name || ' ' || s.last_name AS creator_name, "
        "       s.email AS creator_email, p.sponsor_id, spn.sponsor_type, "
        "       COALESCE(f.faculty_name, o.org_name) AS sponsor_name, "
        "       COALESCE(f.department, o.org_type) AS sponsor_detail, "
        "       sp.course_name, su.company_name, "
        "       COALESCE(sp.course_name, su.company_name) AS subtype_label, "
        "       (p.deadline < CURRENT_DATE) AS deadline_passed "
        "FROM project AS p "
        "JOIN student AS s ON s.student_id = p.creator_id "
        "LEFT OUTER JOIN sponsor AS spn ON spn.sponsor_id = p.sponsor_id "
        "LEFT OUTER JOIN faculty AS f ON f.sponsor_id = p.sponsor_id "
        "LEFT OUTER JOIN organization AS o ON o.sponsor_id = p.sponsor_id "
        "LEFT OUTER JOIN student_project AS sp ON sp.project_id = p.project_id "
        "LEFT OUTER JOIN startup_project AS su ON su.project_id = p.project_id "
        "WHERE p.project_id = %s",
        (project_id,))
    if project is None:
        abort(404)
    deadline_passed = project.pop("deadline_passed")

    viewer = current_student_id()
    requirements = query_all(
        "SELECT pr.skill_id, sk.skill_name, sk.category, pr.min_proficiency, "
        "       (pr.is_mandatory = 1) AS is_mandatory, ss.proficiency AS my_proficiency "
        "FROM project_requirement AS pr "
        "JOIN skill AS sk ON sk.skill_id = pr.skill_id "
        "LEFT OUTER JOIN student_skill AS ss ON ss.skill_id = pr.skill_id "
        "                                  AND ss.student_id = %s "
        "WHERE pr.project_id = %s "
        "ORDER BY pr.is_mandatory DESC, sk.skill_name",
        (viewer, project_id))
    for req in requirements:
        if viewer is None:
            req["my_proficiency"] = None
            req["met"] = None
        else:
            req["met"] = (req["my_proficiency"] is not None
                          and req["my_proficiency"] >= req["min_proficiency"])

    my_application = None
    is_owner = False
    is_member = False
    match_score = None
    qualifies = None
    if viewer is not None:
        row = query_one(
            "SELECT project_match_score(%(me)s, %(pid)s)::int AS match_score, "
            "       student_qualifies(%(me)s, %(pid)s) AS qualifies, "
            "       EXISTS (SELECT 1 FROM membership AS m "
            "               WHERE m.project_id = %(pid)s AND m.student_id = %(me)s) AS is_member",
            {"me": viewer, "pid": project_id})
        match_score = row["match_score"]
        qualifies = row["qualifies"]
        is_member = bool(row["is_member"])
        is_owner = project["creator_id"] == viewer
        my_application = query_one(
            "SELECT a.status, a.applied_on FROM application AS a "
            "WHERE a.student_id = %s AND a.project_id = %s",
            (viewer, project_id))

    # The first rule that applies explains why the Apply button is missing.
    if g.get("user") is None:
        reason = "Sign in as a student to apply."
    elif viewer is None:
        reason = "Only students can apply to projects."
    elif is_owner:
        reason = "This is your project."
    elif is_member:
        reason = "You are already a member of this project."
    elif my_application is not None:
        reason = "You already applied to this project."
    elif project["status"] != "open":
        reason = "This project is not open for applications."
    elif deadline_passed:
        reason = "The application deadline has passed."
    else:
        reason = None

    return render_template(
        "projects/detail.html",
        project=project,
        requirements=requirements,
        teams=_load_teams(project_id),
        my_application=my_application,
        is_owner=is_owner,
        is_member=is_member,
        can_apply=reason is None,
        apply_block_reason=reason,
        match_score=match_score,
        qualifies=qualifies,
        application_counts=_application_counts(project_id),
    )


# --------------------------------------------------------------------------
# 8.6.3 / 8.6.4 Project form (new and edit)
# --------------------------------------------------------------------------

def _empty_form():
    return {"title": "", "description": "", "deadline": "", "project_type": "student",
            "course_name": "", "company_name": "", "sponsor_id": "", "status": "open",
            "team_name": ""}


def _default_requirements():
    return [{"skill_id": None, "min_proficiency": 3, "is_mandatory": True}]


def _read_form(project_type=None):
    """Submitted values as strings. In edit mode ``project_type`` comes from
    the database and the posted value is ignored."""
    data = request.form
    form = {key: clean_text(data.get(key)) for key in _empty_form()}
    # Browsers submit textarea line breaks as "\r\n": store "\n" so that the
    # 500-character check matches what is saved (varchar(500)).
    form["description"] = form["description"].replace("\r\n", "\n").replace("\r", "\n")
    if project_type is not None:
        form["project_type"] = project_type
    return form


def _read_requirements():
    """Requirement rows req-<n>-... sorted by n (gaps allowed), as submitted."""
    indexes = sorted({int(m.group(1)) for m in map(REQ_KEY.match, request.form) if m})
    rows = []
    for n in indexes:
        raw_skill = clean_text(request.form.get(f"req-{n}-skill_id"))
        raw_level = clean_text(request.form.get(f"req-{n}-min_proficiency")) or "3"
        rows.append({
            "raw_skill": raw_skill,
            "skill_id": parse_int(raw_skill),
            "min_proficiency": parse_int(raw_level),
            "is_mandatory": request.form.get(f"req-{n}-is_mandatory") == "1",
        })
    return rows


def _requirements_error(filled, valid_skill_ids):
    """First requirement error of CONTRACT 8.6.3, or None."""
    if any(r["skill_id"] not in valid_skill_ids for r in filled):
        return "Choose skills from the list."
    if any(r["min_proficiency"] is None or not 1 <= r["min_proficiency"] <= 5 for r in filled):
        return "Minimum proficiency must be between 1 and 5."
    skill_ids = [r["skill_id"] for r in filled]
    if len(set(skill_ids)) != len(skill_ids):
        return "Each skill can only be listed once."
    if not filled:
        return "Add at least one required skill."
    if len(filled) > MAX_REQUIREMENTS:
        return f"A project can list at most {MAX_REQUIREMENTS} required skills."
    return None


def _rows_for_template(rows):
    """Submitted rows in order for a re-render (never an empty list)."""
    result = []
    for r in rows:
        level = r["min_proficiency"]
        result.append({"skill_id": r["skill_id"],
                       "min_proficiency": level if level is not None and 1 <= level <= 5 else 3,
                       "is_mandatory": r["is_mandatory"]})
    return result or _default_requirements()


def _validate_project(form, mode, valid_sponsor_ids):
    """Field errors of CONTRACT 8.6.3 / 8.6.4 (requirements are checked apart)."""
    errors_ = {}
    if not form["title"]:
        errors_["title"] = "Title is required."
    elif len(form["title"]) > 100:
        errors_["title"] = "Title must be at most 100 characters."

    if len(form["description"]) > 500:
        errors_["description"] = "Description must be at most 500 characters."

    if mode == "edit" and form["status"] not in STATUSES:
        errors_["status"] = "Choose a valid status."

    deadline = parse_date(form["deadline"])
    if deadline is None:
        errors_["deadline"] = "Enter a valid deadline."
    elif mode == "new" and deadline < date.today():
        errors_["deadline"] = "The deadline cannot be in the past."
    elif mode == "edit" and form["status"] == "open" and deadline < date.today():
        errors_["deadline"] = "An open project needs a deadline today or later."

    if form["project_type"] not in PROJECT_TYPES:
        errors_["project_type"] = "Choose a project type."
    elif form["project_type"] == "student":
        if not form["course_name"] or len(form["course_name"]) > 50:
            errors_["course_name"] = ("Course name is required for a student project "
                                      "(max 50 characters).")
    elif not form["company_name"] or len(form["company_name"]) > 50:
        errors_["company_name"] = ("Company name is required for a startup project "
                                   "(max 50 characters).")

    if form["sponsor_id"] and parse_int(form["sponsor_id"]) not in valid_sponsor_ids:
        errors_["sponsor_id"] = "Choose a sponsor from the list."

    if mode == "new" and len(form["team_name"]) > 50:
        errors_["team_name"] = "Team name must be at most 50 characters."
    return errors_


def _render_form(mode, project, form, requirements, errors_, all_skills, sponsors):
    return render_template(
        "projects/form.html",
        mode=mode,
        project=project,
        form=form,
        requirements=requirements,
        errors=errors_,
        all_skills=all_skills,
        sponsors=sponsors,
        statuses=list(STATUSES),
        min_deadline=date.today().isoformat() if mode == "new" else None,
    )


def _insert_requirements(project_id, filled):
    execute_many(
        "INSERT INTO project_requirement (project_id, skill_id, min_proficiency, is_mandatory) "
        "VALUES (%s, %s, %s, %s)",
        [(project_id, r["skill_id"], r["min_proficiency"], 1 if r["is_mandatory"] else 0)
         for r in filled])


@bp.route("/projects/new", methods=["GET", "POST"])
@student_required
def new():
    """GET/POST /projects/new - template projects/form.html (mode 'new').
    One transaction: project, subtype, requirements, team 1, lead membership.
    Contract 8.6.3."""
    all_skills = load_all_skills()
    sponsors = _load_sponsors()
    if request.method == "GET":
        return _render_form("new", None, _empty_form(), _default_requirements(), {},
                            all_skills, sponsors)

    form = _read_form()
    form["status"] = "open"
    valid_sponsor_ids = {s["sponsor_id"] for group in sponsors.values() for s in group}
    errors_ = _validate_project(form, "new", valid_sponsor_ids)
    rows = _read_requirements()
    filled = [r for r in rows if r["raw_skill"]]
    req_error = _requirements_error(filled, {s["skill_id"] for s in all_skills})
    if req_error:
        errors_["requirements"] = req_error
    if errors_:
        return _render_form("new", None, form, _rows_for_template(rows), errors_,
                            all_skills, sponsors)

    me = current_student_id()
    title = form["title"]
    team_name = form["team_name"] or (title + " Core Team")[:50]
    sponsor_id = parse_int(form["sponsor_id"]) if form["sponsor_id"] else None
    try:
        with transaction():
            project_id = next_id("project", "project_id")
            execute(
                "INSERT INTO project (project_id, title, description, deadline, status, "
                "                     project_type, creator_id, sponsor_id) "
                "VALUES (%s, %s, %s, %s, 'open', %s, %s, %s)",
                (project_id, title, form["description"] or None,
                 parse_date(form["deadline"]), form["project_type"], me, sponsor_id))
            if form["project_type"] == "student":
                execute("INSERT INTO student_project (project_id, course_name) VALUES (%s, %s)",
                        (project_id, form["course_name"]))
            else:
                execute("INSERT INTO startup_project (project_id, company_name) "
                        "VALUES (%s, %s)", (project_id, form["company_name"]))
            _insert_requirements(project_id, filled)
            execute("INSERT INTO team (project_id, team_no, team_name) VALUES (%s, 1, %s)",
                    (project_id, team_name))
            execute("INSERT INTO membership (project_id, student_id, team_no, role, joined_at) "
                    "VALUES (%s, %s, 1, %s, CURRENT_DATE)",
                    (project_id, me, LEAD_ROLE))
            # COMMIT at the end of the block: the deferred matching trigger runs now.
    except psycopg.Error as exc:
        current_app.logger.warning("Project creation failed: %s", exc)
        flash(error_message(exc), "danger")
        return _render_form("new", None, form, _rows_for_template(rows), {},
                            all_skills, sponsors)

    notified = _match_notification_count(project_id)
    if notified == 0:
        flash("Project created! No student matches the requirements yet.", "success")
    else:
        flash("Project created! " + _notified_text(notified), "success")
    return redirect(url_for("projects.detail", project_id=project_id))


@bp.route("/projects/<int:project_id>/edit", methods=["GET", "POST"])
@student_required
def edit(project_id):
    """GET/POST /projects/<project_id>/edit - owner only. Template
    projects/form.html (mode 'edit'). Contract 8.6.4."""
    current = _owned_project(project_id, EDIT_DENIED)
    project = {"project_id": current["project_id"], "title": current["title"],
               "project_type": current["project_type"], "status": current["status"]}
    all_skills = load_all_skills()
    sponsors = _load_sponsors()

    if request.method == "GET":
        form = {
            "title": current["title"],
            "description": current["description"] or "",
            "deadline": current["deadline"].isoformat(),
            "project_type": current["project_type"],
            "course_name": current["course_name"] or "",
            "company_name": current["company_name"] or "",
            "sponsor_id": "" if current["sponsor_id"] is None else str(current["sponsor_id"]),
            "status": current["status"],
            "team_name": "",
        }
        requirements = query_all(
            "SELECT pr.skill_id, pr.min_proficiency, (pr.is_mandatory = 1) AS is_mandatory "
            "FROM project_requirement AS pr "
            "JOIN skill AS sk ON sk.skill_id = pr.skill_id "
            "WHERE pr.project_id = %s "
            "ORDER BY pr.is_mandatory DESC, sk.skill_name",
            (project_id,))
        return _render_form("edit", project, form, requirements or _default_requirements(),
                            {}, all_skills, sponsors)

    form = _read_form(project_type=current["project_type"])
    form["team_name"] = ""
    valid_sponsor_ids = {s["sponsor_id"] for group in sponsors.values() for s in group}
    errors_ = _validate_project(form, "edit", valid_sponsor_ids)
    rows = _read_requirements()
    filled = [r for r in rows if r["raw_skill"]]
    req_error = _requirements_error(filled, {s["skill_id"] for s in all_skills})
    if req_error:
        errors_["requirements"] = req_error
    if errors_:
        return _render_form("edit", project, form, _rows_for_template(rows), errors_,
                            all_skills, sponsors)

    sponsor_id = parse_int(form["sponsor_id"]) if form["sponsor_id"] else None
    before = _match_notification_count(project_id)
    try:
        with transaction():
            # Order matters: a re-open notification must see the new requirements.
            if current["project_type"] == "student":
                execute("UPDATE student_project SET course_name = %s WHERE project_id = %s",
                        (form["course_name"], project_id))
            else:
                execute("UPDATE startup_project SET company_name = %s WHERE project_id = %s",
                        (form["company_name"], project_id))
            execute("DELETE FROM project_requirement WHERE project_id = %s", (project_id,))
            _insert_requirements(project_id, filled)
            execute(
                "UPDATE project SET title = %s, description = %s, deadline = %s, "
                "                   status = %s, sponsor_id = %s "
                "WHERE project_id = %s",
                (form["title"], form["description"] or None, parse_date(form["deadline"]),
                 form["status"], sponsor_id, project_id))
    except psycopg.Error as exc:
        current_app.logger.warning("Project update failed: %s", exc)
        flash(error_message(exc), "danger")
        return _render_form("edit", project, form, _rows_for_template(rows), {},
                            all_skills, sponsors)

    added = _match_notification_count(project_id) - before
    message = "Project updated."
    if added > 0:
        message += " " + _notified_text(added, more=True)
    flash(message, "success")
    return redirect(url_for("projects.detail", project_id=project_id))


# --------------------------------------------------------------------------
# 8.6.5 Manage page
# --------------------------------------------------------------------------

@bp.route("/projects/<int:project_id>/manage")
@student_required
def manage(project_id):
    """GET /projects/<project_id>/manage - owner only. Template
    projects/manage.html. Contract 8.6.5."""
    current = _owned_project(project_id, MANAGE_DENIED)
    status_filter = request.args.get("status", "all")
    if status_filter not in APPLICATION_FILTERS:
        status_filter = "all"

    condition = "" if status_filter == "all" else "AND a.status = %(status)s "
    applications = query_all(
        "SELECT a.student_id, s.first_name || ' ' || s.last_name AS name, s.email, "
        "       a.status, a.applied_on, "
        "       project_match_score(a.student_id, a.project_id)::int AS match_score, "
        "       student_qualifies(a.student_id, a.project_id) AS qualifies, "
        "       (SELECT COUNT(*) FROM student_skill AS ss "
        "        WHERE ss.student_id = a.student_id)::int AS num_skills, "
        "       m.team_no, t.team_name, m.role "
        "FROM application AS a "
        "JOIN student AS s ON s.student_id = a.student_id "
        "LEFT OUTER JOIN membership AS m ON m.project_id = a.project_id "
        "                              AND m.student_id = a.student_id "
        "                              AND a.status = 'accepted' "
        "LEFT OUTER JOIN team AS t ON t.project_id = m.project_id AND t.team_no = m.team_no "
        "WHERE a.project_id = %(pid)s " + condition +
        "ORDER BY (a.status = 'pending') DESC, match_score DESC NULLS LAST, "
        "         a.applied_on, a.student_id",
        {"pid": project_id, "status": status_filter})

    project = {key: current[key] for key in ("project_id", "title", "status", "project_type",
                                             "deadline", "subtype_label")}
    return render_template(
        "projects/manage.html",
        project=project,
        applications=applications,
        filter=status_filter,
        application_counts=_application_counts(project_id),
        teams=_load_teams(project_id, with_email=True),
        default_role=DEFAULT_ROLE,
    )


# --------------------------------------------------------------------------
# 8.6.6 - 8.6.9 Owner actions (POST, always redirect to the manage page)
# --------------------------------------------------------------------------

def _manage_redirect(project_id, anchor=None):
    return redirect(url_for("projects.manage", project_id=project_id, _anchor=anchor))


def _find_application(project_id, student_id):
    return query_one(
        "SELECT a.status, s.first_name || ' ' || s.last_name AS name "
        "FROM application AS a "
        "JOIN student AS s ON s.student_id = a.student_id "
        "WHERE a.project_id = %s AND a.student_id = %s",
        (project_id, student_id))


def _database_error(exc):
    """Last-resort handler for unexpected database errors in write views."""
    current_app.logger.exception("Database error")
    flash(f"Database error: {error_message(exc)}", "danger")


@bp.route("/projects/<int:project_id>/applications/<int:student_id>/accept",
          methods=["POST"])
@student_required
def accept(project_id, student_id):
    """POST - fields team_no ('<n>' or 'new'), new_team_name, role.
    Contract 8.6.6."""
    _owned_project(project_id, MANAGE_DENIED)
    application = _find_application(project_id, student_id)
    if application is None or application["status"] != "pending":
        flash("This application is no longer pending.", "warning")
        return _manage_redirect(project_id)

    role = clean_text(request.form.get("role"))
    if len(role) > 30:
        flash("Role must be at most 30 characters.", "danger")
        return _manage_redirect(project_id)
    role = role or DEFAULT_ROLE

    choice = clean_text(request.form.get("team_no"))
    team_no = None
    if choice == "new":
        team_name = clean_text(request.form.get("new_team_name"))
        if not team_name or len(team_name) > 50:
            flash("Enter a name for the new team (max 50 characters).", "danger")
            return _manage_redirect(project_id)
    else:
        team_no = parse_int(choice, min_value=1, max_value=32767)   # team_no is smallint
        team_name = None
        if team_no is not None:
            team_name = query_value(
                "SELECT team_name FROM team WHERE project_id = %s AND team_no = %s",
                (project_id, team_no))
        if team_name is None:
            flash("Choose a team.", "danger")
            return _manage_redirect(project_id)

    try:
        with transaction():
            if team_no is None:
                team_no = next_id("team", "team_no", project_id=project_id)
                execute("INSERT INTO team (project_id, team_no, team_name) VALUES (%s, %s, %s)",
                        (project_id, team_no, team_name))
            updated = execute(
                "UPDATE application SET status = 'accepted' "
                "WHERE student_id = %s AND project_id = %s AND status = 'pending'",
                (student_id, project_id))
            if updated != 1:
                raise _NotPending()
            execute(
                "INSERT INTO membership (project_id, student_id, team_no, role, joined_at) "
                "VALUES (%s, %s, %s, %s, CURRENT_DATE)",
                (project_id, student_id, team_no, role))
    except _NotPending:
        flash("This application is no longer pending.", "warning")
    except errors.UniqueViolation:
        flash("This student is already a member of the project.", "warning")
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
    except psycopg.Error as exc:
        _database_error(exc)
    else:
        flash(f"{application['name']} was accepted into {team_name}.", "success")
    return _manage_redirect(project_id)


@bp.route("/projects/<int:project_id>/applications/<int:student_id>/reject",
          methods=["POST"])
@student_required
def reject(project_id, student_id):
    """POST - reject a pending application. Contract 8.6.7."""
    _owned_project(project_id, MANAGE_DENIED)
    application = _find_application(project_id, student_id)
    if application is None or application["status"] != "pending":
        flash("This application is no longer pending.", "warning")
        return _manage_redirect(project_id)

    try:
        with transaction():
            updated = execute(
                "UPDATE application SET status = 'rejected' "
                "WHERE student_id = %s AND project_id = %s AND status = 'pending'",
                (student_id, project_id))
            if updated != 1:
                raise _NotPending()
    except _NotPending:
        flash("This application is no longer pending.", "warning")
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
    except psycopg.Error as exc:
        _database_error(exc)
    else:
        flash(f"The application from {application['name']} was rejected.", "info")
    return _manage_redirect(project_id)


@bp.route("/projects/<int:project_id>/teams", methods=["POST"])
@student_required
def create_team(project_id):
    """POST - field team_name. Contract 8.6.8."""
    _owned_project(project_id, MANAGE_DENIED)
    team_name = clean_text(request.form.get("team_name"))
    if not team_name or len(team_name) > 50:
        flash("Team name is required (max 50 characters).", "danger")
        return _manage_redirect(project_id, "teams")

    try:
        with transaction():
            team_no = next_id("team", "team_no", project_id=project_id)
            execute("INSERT INTO team (project_id, team_no, team_name) VALUES (%s, %s, %s)",
                    (project_id, team_no, team_name))
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
    except psycopg.Error as exc:
        _database_error(exc)
    else:
        flash(f'Team "{team_name}" created.', "success")
    return _manage_redirect(project_id, "teams")


@bp.route("/projects/<int:project_id>/members/<int:student_id>/remove",
          methods=["POST"])
@student_required
def remove_member(project_id, student_id):
    """POST - remove a member (not the owner). Contract 8.6.9."""
    project = _owned_project(project_id, MANAGE_DENIED)
    if student_id == project["creator_id"]:
        flash("You cannot remove yourself from your own project.", "danger")
        return _manage_redirect(project_id, "teams")

    member = query_one(
        "SELECT s.first_name || ' ' || s.last_name AS name "
        "FROM membership AS m "
        "JOIN student AS s ON s.student_id = m.student_id "
        "WHERE m.project_id = %s AND m.student_id = %s",
        (project_id, student_id))
    if member is None:
        flash("This student is not a member of the project.", "warning")
        return _manage_redirect(project_id, "teams")

    try:
        with transaction():
            execute("DELETE FROM membership WHERE project_id = %s AND student_id = %s",
                    (project_id, student_id))
            execute("UPDATE application SET status = 'rejected' "
                    "WHERE student_id = %s AND project_id = %s AND status = 'accepted'",
                    (student_id, project_id))
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
    except psycopg.Error as exc:
        _database_error(exc)
    else:
        flash(f"{member['name']} was removed from the project.", "info")
    return _manage_redirect(project_id, "teams")
