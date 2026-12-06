"""applications blueprint: apply to a project, my applications, withdraw.

Owner: BE-2. Contract: docs/CONTRACT.md section 8.7.
"""
import psycopg
from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   url_for)
from psycopg import errors

from app.db import error_message, execute, query_all, query_one, transaction
from app.security import current_student_id, student_required
from app.utils import redirect_next

bp = Blueprint("applications", __name__)

STATUS_FILTERS = ("all", "pending", "accepted", "rejected")


@bp.route("/projects/<int:project_id>/apply", methods=["POST"])
@student_required
def apply(project_id):
    """POST /projects/<project_id>/apply. Contract 8.7.1."""
    me = current_student_id()
    project = query_one(
        "SELECT p.project_id, p.creator_id, p.status, "
        "       (p.deadline < CURRENT_DATE) AS deadline_passed, "
        "       EXISTS (SELECT 1 FROM membership AS m "
        "               WHERE m.project_id = p.project_id AND m.student_id = %(me)s) "
        "         AS is_member, "
        "       EXISTS (SELECT 1 FROM application AS a "
        "               WHERE a.project_id = p.project_id AND a.student_id = %(me)s) "
        "         AS has_applied "
        "FROM project AS p WHERE p.project_id = %(pid)s",
        {"me": me, "pid": project_id})
    if project is None:
        abort(404)
    back = redirect(url_for("projects.detail", project_id=project_id))

    # Friendly checks first; the trigger trg_application_guard is the safety net.
    if project["creator_id"] == me:
        problem = "You cannot apply to your own project."
    elif project["is_member"]:
        problem = "You are already a member of this project."
    elif project["has_applied"]:
        problem = "You already applied to this project."
    elif project["status"] != "open":
        problem = "This project is not open for applications."
    elif project["deadline_passed"]:
        problem = "The application deadline has passed."
    else:
        problem = None
    if problem:
        flash(problem, "warning")
        return back

    try:
        with transaction():
            execute("INSERT INTO application (student_id, project_id, status, applied_on) "
                    "VALUES (%s, %s, 'pending', CURRENT_DATE)",
                    (me, project_id))
    except errors.UniqueViolation:
        flash("You already applied to this project.", "warning")
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
    except psycopg.Error as exc:
        current_app.logger.exception("Database error")
        flash(f"Database error: {error_message(exc)}", "danger")
    else:
        flash("Application sent! The project owner has been notified.", "success")
    return back


@bp.route("/applications")
@student_required
def mine():
    """GET /applications?status=all|pending|accepted|rejected - template
    applications/mine.html. Contract 8.7.2."""
    me = current_student_id()
    status_filter = request.args.get("status", "all")
    if status_filter not in STATUS_FILTERS:
        status_filter = "all"

    condition = "" if status_filter == "all" else "AND a.status = %(status)s "
    applications = query_all(
        "SELECT a.project_id, p.title, p.project_type, p.status AS project_status, "
        "       p.deadline, p.creator_id, s.first_name || ' ' || s.last_name AS creator_name, "
        "       COALESCE(sp.course_name, su.company_name) AS subtype_label, "
        "       a.status, a.applied_on, "
        "       project_match_score(a.student_id, a.project_id)::int AS match_score, "
        "       m.team_no, t.team_name, m.role "
        "FROM application AS a "
        "JOIN project AS p ON p.project_id = a.project_id "
        "JOIN student AS s ON s.student_id = p.creator_id "
        "LEFT OUTER JOIN student_project AS sp ON sp.project_id = p.project_id "
        "LEFT OUTER JOIN startup_project AS su ON su.project_id = p.project_id "
        "LEFT OUTER JOIN membership AS m ON m.project_id = a.project_id "
        "                              AND m.student_id = a.student_id "
        "                              AND a.status = 'accepted' "
        "LEFT OUTER JOIN team AS t ON t.project_id = m.project_id AND t.team_no = m.team_no "
        "WHERE a.student_id = %(me)s " + condition +
        "ORDER BY a.applied_on DESC, a.project_id DESC",
        {"me": me, "status": status_filter})

    counts = query_one(
        'SELECT COUNT(*)::int AS "all", '
        "       COUNT(*) FILTER (WHERE a.status = 'pending')::int AS pending, "
        "       COUNT(*) FILTER (WHERE a.status = 'accepted')::int AS accepted, "
        "       COUNT(*) FILTER (WHERE a.status = 'rejected')::int AS rejected "
        "FROM application AS a WHERE a.student_id = %s",
        (me,))

    return render_template("applications/mine.html", applications=applications,
                           filter=status_filter, counts=dict(counts))


@bp.route("/applications/<int:project_id>/withdraw", methods=["POST"])
@student_required
def withdraw(project_id):
    """POST /applications/<project_id>/withdraw - pending only. Contract 8.7.3."""
    try:
        with transaction():
            deleted = execute(
                "DELETE FROM application "
                "WHERE student_id = %s AND project_id = %s AND status = 'pending'",
                (current_student_id(), project_id))
    except psycopg.Error as exc:
        current_app.logger.exception("Database error")
        flash(f"Database error: {error_message(exc)}", "danger")
    else:
        if deleted == 0:
            flash("Only pending applications can be withdrawn.", "warning")
        else:
            flash("Your application was withdrawn.", "info")
    return redirect_next("applications.mine")
