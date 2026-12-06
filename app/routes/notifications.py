"""notifications blueprint: notification center of a student.

Owner: BE-1. Contract: docs/CONTRACT.md section 8.4.

Notifications are created only by the database triggers of
database/team_11_triggers_and_functions.sql; the message text of the
'match', 'application' and 'team' notifications is built by the
notification_message view.
"""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from psycopg import errors

from app.db import error_message, execute, query_all, query_one, transaction
from app.security import current_student_id, student_required
from app.utils import get_page, paginate, redirect_next

bp = Blueprint("notifications", __name__)

FILTERS = ("all", "unread")


# Endpoint "notifications.list". The function is not named list() so that
# the built-in list() stays usable in this module.
@bp.route("/notifications", endpoint="list")
@student_required
def list_notifications():
    """GET /notifications?filter=all|unread&page=n - template
    notifications/list.html (reads the notification_message view).
    Contract 8.4.1."""
    student_id = current_student_id()
    current_filter = request.args.get("filter", "all")
    if current_filter not in FILTERS:
        current_filter = "all"
    only_unread = current_filter == "unread"

    row = query_one("SELECT COUNT(*)::int AS total, "
                    "       (COUNT(*) FILTER (WHERE n.is_read = 0))::int AS unread "
                    "FROM notification AS n "
                    "WHERE n.student_id = %s", (student_id,))
    counts = {"all": row["total"], "unread": row["unread"]}

    pagination = paginate(counts[current_filter], get_page(),
                          current_app.config["NOTIFICATIONS_PER_PAGE"])
    notifications = query_all(
        "SELECT nm.notif_no, nm.type, nm.content, (nm.is_read = 1) AS is_read, "
        "       nm.created_at, nm.related_project_id, p.title AS project_title "
        "FROM notification_message AS nm "
        "LEFT OUTER JOIN project AS p ON p.project_id = nm.related_project_id "
        "WHERE nm.student_id = %(student_id)s "
        "  AND (NOT %(only_unread)s OR nm.is_read = 0) "
        "ORDER BY nm.created_at DESC, nm.notif_no DESC "
        "LIMIT %(limit)s OFFSET %(offset)s",
        {"student_id": student_id, "only_unread": only_unread,
         "limit": pagination["per_page"], "offset": pagination["offset"]})

    return render_template("notifications/list.html",
                           notifications=notifications,
                           filter=current_filter,
                           counts=counts,
                           pagination=pagination,
                           params={"filter": "unread"} if only_unread else {})


@bp.route("/notifications/<int:notif_no>/read", methods=["POST"])
@student_required
def mark_read(notif_no):
    """POST /notifications/<notif_no>/read - optional field next. Contract 8.4.2."""
    try:
        with transaction():
            updated = execute("UPDATE notification SET is_read = 1 "
                              "WHERE student_id = %s AND notif_no = %s",
                              (current_student_id(), notif_no))
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
        return redirect(url_for("notifications.list"))
    if not updated:
        abort(404)
    return redirect_next("notifications.list")


@bp.route("/notifications/read-all", methods=["POST"])
@student_required
def mark_all_read():
    """POST /notifications/read-all. Contract 8.4.3."""
    try:
        with transaction():
            updated = execute("UPDATE notification SET is_read = 1 "
                              "WHERE student_id = %s AND is_read = 0",
                              (current_student_id(),))
    except errors.IntegrityError as exc:
        flash(error_message(exc), "danger")
        return redirect(url_for("notifications.list"))

    if updated:
        noun = "notification" if updated == 1 else "notifications"
        flash(f"{updated} {noun} marked as read.", "success")
    else:
        flash("You have no unread notifications.", "info")
    return redirect(url_for("notifications.list"))
