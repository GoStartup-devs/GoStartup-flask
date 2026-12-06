"""main blueprint: landing page and dashboards.

Owner: BE-2. Contract: docs/CONTRACT.md section 8.1.
"""
from flask import Blueprint, abort, g, redirect, render_template, url_for

from app.db import query_all, query_one
from app.routes.projects import fetch_project_cards
from app.security import current_faculty_id, current_student_id, is_student, login_required

bp = Blueprint("main", __name__)

FEATURED_LIMIT = 6
TOP_SKILLS_LIMIT = 8
RECOMMENDED_LIMIT = 6
RECENT_NOTIFICATIONS_LIMIT = 5
RECENT_ENDORSEMENTS_LIMIT = 10


@bp.route("/")
def index():
    """GET / - landing page (signed-in users are redirected to the dashboard).
    Template: index.html. Contract 8.1.1."""
    if g.get("user") is not None:
        return redirect(url_for("main.dashboard"))

    stats = query_one(
        "SELECT (SELECT COUNT(*) FROM student)::int AS students, "
        "       (SELECT COUNT(*) FROM faculty)::int AS faculty, "
        "       (SELECT COUNT(*) FROM organization)::int AS organizations, "
        "       (SELECT COUNT(*) FROM project)::int AS projects, "
        "       (SELECT COUNT(*) FROM project WHERE status = 'open')::int AS open_projects, "
        "       (SELECT COUNT(*) FROM skill)::int AS skills, "
        "       (SELECT COUNT(*) FROM application)::int AS applications, "
        "       (SELECT COUNT(*) FROM team)::int AS teams")

    # Visitors only: viewer None, so match_score / qualifies are None.
    featured = fetch_project_cards(
        None,
        where="p.status = 'open' AND p.deadline >= CURRENT_DATE",
        order_by="num_applications DESC, p.deadline ASC, p.project_id DESC",
        limit=FEATURED_LIMIT)

    top_skills = query_all(
        "SELECT sk.skill_id, sk.skill_name, sk.category, "
        "       COUNT(ss.student_id)::int AS num_students "
        "FROM skill AS sk "
        "JOIN student_skill AS ss ON ss.skill_id = sk.skill_id "
        "GROUP BY sk.skill_id, sk.skill_name, sk.category "
        "ORDER BY num_students DESC, sk.skill_name ASC "
        "LIMIT %s",
        (TOP_SKILLS_LIMIT,))

    return render_template("index.html", stats=dict(stats), featured=featured,
                           top_skills=top_skills)


@bp.route("/dashboard")
@login_required
def dashboard():
    """GET /dashboard - dashboard.html (students) or dashboard_faculty.html
    (faculty). Contract 8.1.2."""
    if is_student():
        return _student_dashboard(current_student_id())
    return _faculty_dashboard(current_faculty_id())


def _student_dashboard(student_id):
    student = query_one(
        "SELECT s.student_id, s.first_name, s.last_name, s.email, s.birth_date "
        "FROM student AS s WHERE s.student_id = %s",
        (student_id,))
    if student is None:
        abort(404)

    stats = query_one(
        "SELECT (SELECT COUNT(*) FROM notification AS n "
        "        WHERE n.student_id = %(me)s AND n.is_read = 0)::int AS unread_notifications, "
        "       (SELECT COUNT(*) FROM application AS a "
        "        WHERE a.student_id = %(me)s AND a.status = 'pending')::int "
        "         AS pending_applications, "
        "       (SELECT COUNT(*) FROM application AS a "
        "        WHERE a.student_id = %(me)s AND a.status = 'accepted')::int "
        "         AS accepted_applications, "
        "       (SELECT COUNT(*) FROM project AS p "
        "        WHERE p.creator_id = %(me)s)::int AS my_projects, "
        "       (SELECT COUNT(*) FROM membership AS m "
        "        WHERE m.student_id = %(me)s)::int AS my_teams, "
        "       (SELECT COUNT(*) FROM student_skill AS ss "
        "        WHERE ss.student_id = %(me)s)::int AS skills, "
        "       (SELECT COUNT(*) FROM endorsement AS e "
        "        WHERE e.student_id = %(me)s)::int AS endorsements",
        {"me": student_id})

    # Open projects I could join, best match first.
    recommended = fetch_project_cards(
        student_id,
        where="p.status = 'open' AND p.deadline >= CURRENT_DATE "
              "AND p.creator_id <> %(viewer)s "
              "AND NOT EXISTS (SELECT 1 FROM membership AS m "
              "                WHERE m.project_id = p.project_id AND m.student_id = %(viewer)s) "
              "AND NOT EXISTS (SELECT 1 FROM application AS a "
              "                WHERE a.project_id = p.project_id AND a.student_id = %(viewer)s) "
              "AND project_match_score(%(viewer)s::int, p.project_id) > 0",
        order_by="qualifies DESC, match_score DESC, p.deadline ASC, p.project_id DESC",
        limit=RECOMMENDED_LIMIT)

    recent_notifications = query_all(
        "SELECT nm.notif_no, nm.type, nm.content, (nm.is_read = 1) AS is_read, "
        "       nm.created_at, nm.related_project_id, p.title AS project_title "
        "FROM notification_message AS nm "
        "LEFT OUTER JOIN project AS p ON p.project_id = nm.related_project_id "
        "WHERE nm.student_id = %s "
        "ORDER BY nm.created_at DESC, nm.notif_no DESC "
        "LIMIT %s",
        (student_id, RECENT_NOTIFICATIONS_LIMIT))

    my_projects = query_all(
        "SELECT p.project_id, p.title, p.status, p.project_type, p.deadline, "
        "       (SELECT COUNT(*) FROM application AS a "
        "        WHERE a.project_id = p.project_id AND a.status = 'pending')::int "
        "         AS pending_count, "
        "       (SELECT COUNT(*) FROM membership AS m "
        "        WHERE m.project_id = p.project_id)::int AS member_count, "
        "       (SELECT COUNT(*) FROM team AS t "
        "        WHERE t.project_id = p.project_id)::int AS team_count, "
        "       (SELECT COUNT(*) FROM notification AS n "
        "        WHERE n.type = 'match' AND n.related_project_id = p.project_id)::int "
        "         AS notified_count "
        "FROM project AS p "
        "WHERE p.creator_id = %s "
        "ORDER BY p.project_id DESC",
        (student_id,))

    my_teams = query_all(
        "SELECT m.project_id, p.title, p.status AS project_status, m.team_no, t.team_name, "
        "       m.role, m.joined_at, (p.creator_id = m.student_id) AS is_owner "
        "FROM membership AS m "
        "JOIN project AS p ON p.project_id = m.project_id "
        "JOIN team AS t ON t.project_id = m.project_id AND t.team_no = m.team_no "
        "WHERE m.student_id = %s "
        "ORDER BY m.joined_at DESC, m.project_id DESC",
        (student_id,))

    return render_template(
        "dashboard.html",
        student=student,
        stats=dict(stats),
        recommended=recommended,
        recent_notifications=recent_notifications,
        my_projects=my_projects,
        my_teams=my_teams,
    )


def _faculty_dashboard(faculty_id):
    faculty = query_one(
        "SELECT f.faculty_id, f.sponsor_id, f.faculty_name, f.department, f.email "
        "FROM faculty AS f WHERE f.faculty_id = %s",
        (faculty_id,))
    if faculty is None:
        abort(404)

    stats = query_one(
        "SELECT (SELECT COUNT(*) FROM endorsement AS e "
        "        WHERE e.faculty_id = %(fid)s)::int AS endorsements_given, "
        "       (SELECT COUNT(DISTINCT e.student_id) FROM endorsement AS e "
        "        WHERE e.faculty_id = %(fid)s)::int AS students_endorsed, "
        "       (SELECT COUNT(*) FROM project AS p "
        "        WHERE p.sponsor_id = %(sid)s)::int AS sponsored_projects, "
        "       (SELECT COUNT(*) FROM project AS p "
        "        WHERE p.sponsor_id = %(sid)s AND p.status = 'open')::int "
        "         AS open_sponsored_projects",
        {"fid": faculty_id, "sid": faculty["sponsor_id"]})

    recent_endorsements = query_all(
        "SELECT e.student_id, s.first_name || ' ' || s.last_name AS student_name, "
        "       e.skill_id, sk.skill_name, e.endorsed_on "
        "FROM endorsement AS e "
        "JOIN student AS s ON s.student_id = e.student_id "
        "JOIN skill AS sk ON sk.skill_id = e.skill_id "
        "WHERE e.faculty_id = %s "
        "ORDER BY e.endorsed_on DESC, s.last_name, s.first_name, sk.skill_name "
        "LIMIT %s",
        (faculty_id, RECENT_ENDORSEMENTS_LIMIT))

    sponsored_projects = query_all(
        "SELECT p.project_id, p.title, p.status, p.project_type, p.deadline, p.creator_id, "
        "       s.first_name || ' ' || s.last_name AS creator_name, "
        "       (SELECT COUNT(*) FROM membership AS m "
        "        WHERE m.project_id = p.project_id)::int AS member_count, "
        "       (SELECT COUNT(*) FROM application AS a "
        "        WHERE a.project_id = p.project_id)::int AS num_applications "
        "FROM project AS p "
        "JOIN student AS s ON s.student_id = p.creator_id "
        "WHERE p.sponsor_id = %s "
        "ORDER BY p.deadline DESC, p.project_id DESC",
        (faculty["sponsor_id"],))

    return render_template(
        "dashboard_faculty.html",
        faculty=faculty,
        stats=dict(stats),
        recent_endorsements=recent_endorsements,
        sponsored_projects=sponsored_projects,
    )
