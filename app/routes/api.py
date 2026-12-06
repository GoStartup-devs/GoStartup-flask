"""api blueprint: small JSON endpoints used by static/js/app.js.

Owner: BE-1. Contract: docs/CONTRACT.md section 8.4.4.
"""
from flask import Blueprint, jsonify

from app.db import query_value
from app.security import current_student_id

bp = Blueprint("api", __name__)


@bp.route("/api/notifications/unread-count")
def unread_count():
    """GET /api/notifications/unread-count -> {"unread": n} (0 when the
    visitor is not a signed-in student). Contract 8.4.4."""
    student_id = current_student_id()
    unread = 0
    if student_id is not None:
        unread = query_value("SELECT COUNT(*) FROM notification AS n "
                             "WHERE n.student_id = %s AND n.is_read = 0",
                             (student_id,), default=0)
    response = jsonify({"unread": int(unread)})
    response.headers["Cache-Control"] = "no-store"
    return response
