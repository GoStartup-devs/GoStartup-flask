"""students blueprint: own profile (info, skills, interests), student
directory, public profiles and faculty endorsements.

Owner: BE-1. Contract: docs/CONTRACT.md section 8.3.
"""
from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   session, url_for)
from psycopg import errors

from app.db import error_message, execute, query_all, query_one, query_value, transaction
from app.routes.auth import validate_person
from app.security import (current_faculty_id, current_student_id, faculty_required,
                          is_faculty, is_student, login_required, student_required)
from app.utils import (PROFICIENCY_LABELS, clean_params, clean_text, get_page, paginate,
                       parse_int)

bp = Blueprint("students", __name__)

INTEREST_MAX = 50


# --------------------------------------------------------------------------
# Queries shared by the profile page and the public profile
# --------------------------------------------------------------------------

def _get_student(student_id):
    return query_one("SELECT s.student_id, s.first_name, s.last_name, s.email, s.birth_date "
                     "FROM student AS s "
                     "WHERE s.student_id = %s", (student_id,))


def _get_skills(student_id, faculty_id=None):
    """Skills of a student, ORDER BY category, skill_name. ``endorsed_by_me``
    is False when faculty_id is None (the comparison with NULL is never true)."""
    return query_all(
        "SELECT sk.skill_id, sk.skill_name, sk.category, sk.parent_skill_id, "
        "       par.skill_name AS parent_skill_name, ss.proficiency, "
        "       (SELECT COUNT(*) FROM endorsement AS e "
        "        WHERE e.student_id = ss.student_id "
        "          AND e.skill_id = ss.skill_id)::int AS endorsement_count, "
        "       EXISTS (SELECT 1 FROM endorsement AS e "
        "               WHERE e.student_id = ss.student_id "
        "                 AND e.skill_id = ss.skill_id "
        "                 AND e.faculty_id = %s) AS endorsed_by_me "
        "FROM student_skill AS ss "
        "JOIN skill AS sk ON sk.skill_id = ss.skill_id "
        "LEFT OUTER JOIN skill AS par ON par.skill_id = sk.parent_skill_id "
        "WHERE ss.student_id = %s "
        "ORDER BY sk.category, sk.skill_name", (faculty_id, student_id))


def _get_interests(student_id):
    rows = query_all("SELECT si.interest "
                     "FROM student_interest AS si "
                     "WHERE si.student_id = %s "
                     "ORDER BY LOWER(si.interest), si.interest", (student_id,))
    return [row["interest"] for row in rows]


def _get_endorsements(student_id):
    return query_all("SELECT e.faculty_id, f.faculty_name, f.department, e.skill_id, "
                     "       sk.skill_name, e.endorsed_on "
                     "FROM endorsement AS e "
                     "JOIN faculty AS f ON f.faculty_id = e.faculty_id "
                     "JOIN skill AS sk ON sk.skill_id = e.skill_id "
                     "WHERE e.student_id = %s "
                     "ORDER BY e.endorsed_on DESC, f.faculty_name, sk.skill_name",
                     (student_id,))


def _all_skills():
    """Skill options for selects (contract 6.3)."""
    return query_all("SELECT sk.skill_id, sk.skill_name, sk.category, "
                     "       par.skill_name AS parent_skill_name "
                     "FROM skill AS sk "
                     "LEFT OUTER JOIN skill AS par ON par.skill_id = sk.parent_skill_id "
                     "ORDER BY sk.category, sk.skill_name")


def _profile_redirect(anchor):
    return redirect(url_for("students.profile", _anchor=anchor))


def _match_count(student_id):
    return query_value("SELECT COUNT(*) FROM notification AS n "
                       "WHERE n.student_id = %s AND n.type = 'match'",
                       (student_id,), default=0)


# --------------------------------------------------------------------------
# Own profile
# --------------------------------------------------------------------------

@bp.route("/profile")
@student_required
def profile():
    """GET /profile - template students/profile.html. Contract 8.3.1."""
    student_id = current_student_id()
    student = _get_student(student_id)
    if student is None:
        abort(404)

    skills = _get_skills(student_id)
    for skill in skills:
        # endorsed_by_me only makes sense on the public profile
        skill.pop("endorsed_by_me", None)

    stats = query_one(
        "SELECT (SELECT COUNT(*) FROM project AS p WHERE p.creator_id = %(id)s)::int "
        "         AS created_projects, "
        "       (SELECT COUNT(*) FROM membership AS m WHERE m.student_id = %(id)s)::int "
        "         AS teams, "
        "       (SELECT COUNT(*) FROM application AS a WHERE a.student_id = %(id)s)::int "
        "         AS applications, "
        "       (SELECT COUNT(*) FROM endorsement AS e WHERE e.student_id = %(id)s)::int "
        "         AS endorsements", {"id": student_id})

    return render_template("students/profile.html",
                           student=student,
                           skills=skills,
                           interests=_get_interests(student_id),
                           endorsements=_get_endorsements(student_id),
                           all_skills=_all_skills(),
                           stats=dict(stats))


@bp.route("/profile/info", methods=["POST"])
@student_required
def update_info():
    """POST /profile/info - first_name, last_name, birth_date. Contract 8.3.2."""
    student_id = current_student_id()
    form = {
        "first_name": clean_text(request.form.get("first_name")),
        "last_name": clean_text(request.form.get("last_name")),
        "birth_date": clean_text(request.form.get("birth_date")),
    }
    errors_found, birth_date = validate_person(form)
    if errors_found:
        flash(next(iter(errors_found.values())), "danger")
        return _profile_redirect("info")

    try:
        with transaction():
            updated = execute("UPDATE student "
                              "SET first_name = %s, last_name = %s, birth_date = %s "
                              "WHERE student_id = %s",
                              (form["first_name"], form["last_name"], birth_date, student_id))
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
        return _profile_redirect("info")

    if not updated:
        abort(404)
    user = dict(session["user"])
    user["name"] = form["first_name"] + " " + form["last_name"]
    session["user"] = user
    flash("Your information was updated.", "success")
    return _profile_redirect("info")


@bp.route("/profile/skills", methods=["POST"])
@student_required
def save_skill():
    """POST /profile/skills - add or update (upsert) a skill. Contract 8.3.3."""
    student_id = current_student_id()
    skill_id = parse_int(request.form.get("skill_id"))
    skill_name = None
    if skill_id is not None:
        skill_name = query_value("SELECT sk.skill_name FROM skill AS sk "
                                 "WHERE sk.skill_id = %s", (skill_id,))
    if skill_name is None:
        flash("Choose a skill from the list.", "danger")
        return _profile_redirect("skills")

    proficiency = parse_int(request.form.get("proficiency"), min_value=1, max_value=5)
    if proficiency is None:
        flash("Proficiency must be between 1 and 5.", "danger")
        return _profile_redirect("skills")

    try:
        with transaction():
            before = _match_count(student_id)
            # trg_student_skill_match may insert match notifications here
            row = query_one(
                "INSERT INTO student_skill (student_id, skill_id, proficiency) "
                "VALUES (%s, %s, %s) "
                "ON CONFLICT (student_id, skill_id) "
                "DO UPDATE SET proficiency = EXCLUDED.proficiency "
                "RETURNING (xmax = 0) AS inserted",
                (student_id, skill_id, proficiency))
            new_matches = _match_count(student_id) - before
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
        return _profile_redirect("skills")

    label = PROFICIENCY_LABELS[proficiency]
    if row["inserted"]:
        message = f"Skill added: {skill_name} ({label})."
    else:
        message = f"Skill updated: {skill_name} is now {label}."
    if new_matches > 0:
        message += (f" You now match {new_matches} more open "
                    f"{'project' if new_matches == 1 else 'projects'}.")
    flash(message, "success")
    return _profile_redirect("skills")


@bp.route("/profile/skills/<int:skill_id>/delete", methods=["POST"])
@student_required
def delete_skill(skill_id):
    """POST /profile/skills/<skill_id>/delete. Contract 8.3.4."""
    student_id = current_student_id()
    skill_name = query_value("SELECT sk.skill_name "
                             "FROM student_skill AS ss "
                             "JOIN skill AS sk ON sk.skill_id = ss.skill_id "
                             "WHERE ss.student_id = %s AND ss.skill_id = %s",
                             (student_id, skill_id))
    if skill_name is None:
        flash("This skill is not in your profile.", "warning")
        return _profile_redirect("skills")

    try:
        with transaction():
            # endorsements of a skill the student no longer claims are removed too
            execute("DELETE FROM endorsement WHERE student_id = %s AND skill_id = %s",
                    (student_id, skill_id))
            deleted = execute("DELETE FROM student_skill WHERE student_id = %s AND skill_id = %s",
                              (student_id, skill_id))
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
        return _profile_redirect("skills")

    if deleted:
        flash(f"Skill removed: {skill_name}.", "info")
    else:
        flash("This skill is not in your profile.", "warning")
    return _profile_redirect("skills")


@bp.route("/profile/interests", methods=["POST"])
@student_required
def add_interest():
    """POST /profile/interests - field interest. Contract 8.3.5."""
    student_id = current_student_id()
    interest = clean_text(request.form.get("interest"))
    if not 1 <= len(interest) <= INTEREST_MAX:
        flash("An interest must be 1 to 50 characters long.", "danger")
        return _profile_redirect("interests")

    exists = query_value("SELECT EXISTS (SELECT 1 FROM student_interest AS si "
                         "               WHERE si.student_id = %s "
                         "                 AND LOWER(si.interest) = LOWER(%s))",
                         (student_id, interest), default=False)
    if exists:
        flash("You already listed this interest.", "warning")
        return _profile_redirect("interests")

    try:
        with transaction():
            execute("INSERT INTO student_interest (student_id, interest) VALUES (%s, %s)",
                    (student_id, interest))
    except errors.UniqueViolation:
        flash("You already listed this interest.", "warning")
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
    else:
        flash(f"Interest added: {interest}.", "success")
    return _profile_redirect("interests")


@bp.route("/profile/interests/delete", methods=["POST"])
@student_required
def delete_interest():
    """POST /profile/interests/delete - field interest. Contract 8.3.6."""
    student_id = current_student_id()
    interest = clean_text(request.form.get("interest"))
    deleted = 0
    if interest:
        try:
            with transaction():
                deleted = execute("DELETE FROM student_interest "
                                  "WHERE student_id = %s AND interest = %s",
                                  (student_id, interest))
        except errors.IntegrityError as exc:
            flash(error_message(exc), "danger")
            return _profile_redirect("interests")

    if deleted:
        flash("Interest removed.", "info")
    else:
        flash("This interest is not in your profile.", "warning")
    return _profile_redirect("interests")


# --------------------------------------------------------------------------
# Directory and public profiles
# --------------------------------------------------------------------------

# One static query for every combination of filters: an empty filter is passed
# as NULL and its condition is then always true. Without a skill filter the
# LEFT JOIN finds nothing (skill_id = NULL), so matched_proficiency is NULL and
# the ORDER BY falls back to last_name, first_name.
DIRECTORY_FROM = """
FROM student AS s
LEFT OUTER JOIN student_skill AS fss ON fss.student_id = s.student_id
                                    AND fss.skill_id = %(skill_id)s
WHERE (%(pattern)s::text IS NULL
       OR s.first_name || ' ' || s.last_name ILIKE %(pattern)s
       OR s.email ILIKE %(pattern)s)
  AND (%(skill_id)s::int IS NULL OR fss.proficiency >= %(min_proficiency)s)
"""

DIRECTORY_SELECT = """
SELECT s.student_id, s.first_name, s.last_name,
       s.first_name || ' ' || s.last_name AS name, s.email,
       (SELECT COUNT(*) FROM student_skill AS ss
        WHERE ss.student_id = s.student_id)::int AS num_skills,
       (SELECT COUNT(*) FROM endorsement AS e
        WHERE e.student_id = s.student_id)::int AS endorsement_count,
       COALESCE((SELECT json_agg(json_build_object('skill_name', t.skill_name,
                                                   'proficiency', t.proficiency)
                                 ORDER BY t.proficiency DESC, t.skill_name)
                 FROM (SELECT sk.skill_name, ss.proficiency
                       FROM student_skill AS ss
                       JOIN skill AS sk ON sk.skill_id = ss.skill_id
                       WHERE ss.student_id = s.student_id
                       ORDER BY ss.proficiency DESC, sk.skill_name
                       LIMIT 3) AS t), '[]'::json) AS top_skills,
       fss.proficiency AS matched_proficiency
""" + DIRECTORY_FROM + """
ORDER BY fss.proficiency DESC NULLS LAST, s.last_name, s.first_name, s.student_id
LIMIT %(limit)s OFFSET %(offset)s
"""


def _like_pattern(text):
    """'%text%' for ILIKE, with the wildcard characters of the search escaped."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@bp.route("/students")
@login_required
def directory():
    """GET /students - search by name / skill / min proficiency, paginated.
    Template students/directory.html. Contract 8.3.7."""
    q = clean_text(request.args.get("q"))
    skill_id = parse_int(request.args.get("skill_id"), min_value=1)
    min_proficiency = parse_int(request.args.get("min_proficiency"), default=1,
                                min_value=1, max_value=5)

    selected_skill = None
    if skill_id is not None:
        selected_skill = query_one("SELECT sk.skill_id, sk.skill_name FROM skill AS sk "
                                   "WHERE sk.skill_id = %s", (skill_id,))
        if selected_skill is None:
            skill_id = None

    params_sql = {"pattern": _like_pattern(q) if q else None,
                  "skill_id": skill_id,
                  "min_proficiency": min_proficiency}
    total = query_value("SELECT COUNT(*) " + DIRECTORY_FROM, params_sql, default=0)
    pagination = paginate(total, get_page(), current_app.config["STUDENTS_PER_PAGE"])
    students = query_all(DIRECTORY_SELECT,
                         dict(params_sql, limit=pagination["per_page"],
                              offset=pagination["offset"]))

    return render_template(
        "students/directory.html",
        students=students,
        filters={"q": q, "skill_id": skill_id, "min_proficiency": min_proficiency},
        selected_skill=selected_skill,
        all_skills=_all_skills(),
        pagination=pagination,
        params=clean_params(q=q, skill_id=skill_id,
                            min_proficiency=min_proficiency if min_proficiency > 1 else None))


@bp.route("/students/<int:student_id>")
@login_required
def view(student_id):
    """GET /students/<student_id> - public profile. Template students/view.html.
    Contract 8.3.8."""
    student = _get_student(student_id)
    if student is None:
        abort(404)

    faculty_id = current_faculty_id()
    created_projects = query_all("SELECT p.project_id, p.title, p.status, p.project_type, "
                                 "       p.deadline "
                                 "FROM project AS p "
                                 "WHERE p.creator_id = %s "
                                 "ORDER BY p.project_id DESC", (student_id,))
    memberships = query_all("SELECT m.project_id, p.title, p.status AS project_status, "
                            "       m.team_no, t.team_name, m.role, m.joined_at "
                            "FROM membership AS m "
                            "JOIN project AS p ON p.project_id = m.project_id "
                            "JOIN team AS t ON t.project_id = m.project_id "
                            "              AND t.team_no = m.team_no "
                            "WHERE m.student_id = %s "
                            "ORDER BY m.joined_at DESC, m.project_id DESC", (student_id,))
    endorsable_skills = []
    if faculty_id is not None:
        endorsable_skills = query_all(
            "SELECT ss.skill_id, sk.skill_name, ss.proficiency "
            "FROM student_skill AS ss "
            "JOIN skill AS sk ON sk.skill_id = ss.skill_id "
            "WHERE ss.student_id = %s "
            "  AND NOT EXISTS (SELECT 1 FROM endorsement AS e "
            "                  WHERE e.faculty_id = %s "
            "                    AND e.student_id = ss.student_id "
            "                    AND e.skill_id = ss.skill_id) "
            "ORDER BY sk.skill_name", (student_id, faculty_id))

    return render_template(
        "students/view.html",
        student=student,
        skills=_get_skills(student_id, faculty_id),
        interests=_get_interests(student_id),
        endorsements=_get_endorsements(student_id),
        created_projects=created_projects,
        memberships=memberships,
        is_self=is_student() and current_student_id() == student_id,
        can_endorse=is_faculty(),
        endorsable_skills=endorsable_skills)


@bp.route("/students/<int:student_id>/endorse", methods=["POST"])
@faculty_required
def endorse(student_id):
    """POST /students/<student_id>/endorse - field skill_id. Contract 8.3.9."""
    student = _get_student(student_id)
    if student is None:
        abort(404)
    faculty_id = current_faculty_id()
    back = redirect(url_for("students.view", student_id=student_id, _anchor="skills"))

    skill_id = parse_int(request.form.get("skill_id"))
    skill_name = None
    if skill_id is not None:
        skill_name = query_value("SELECT sk.skill_name "
                                 "FROM student_skill AS ss "
                                 "JOIN skill AS sk ON sk.skill_id = ss.skill_id "
                                 "WHERE ss.student_id = %s AND ss.skill_id = %s",
                                 (student_id, skill_id))
    if skill_name is None:
        flash("This student has not listed that skill.", "danger")
        return back

    already = query_value("SELECT EXISTS (SELECT 1 FROM endorsement AS e "
                          "               WHERE e.faculty_id = %s AND e.student_id = %s "
                          "                 AND e.skill_id = %s)",
                          (faculty_id, student_id, skill_id), default=False)
    if already:
        flash("You have already endorsed this skill.", "warning")
        return back

    try:
        with transaction():
            # trg_endorsement_created notifies the student
            execute("INSERT INTO endorsement (faculty_id, student_id, skill_id, endorsed_on) "
                    "VALUES (%s, %s, %s, CURRENT_DATE)",
                    (faculty_id, student_id, skill_id))
    except errors.UniqueViolation:
        flash("You have already endorsed this skill.", "warning")
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
    else:
        name = student["first_name"] + " " + student["last_name"]
        flash(f"You endorsed {name}'s {skill_name} skill.", "success")
    return back
