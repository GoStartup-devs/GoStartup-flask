"""api blueprint: small JSON endpoints used by static/js/app.js, and the
real-time event stream used by static/js/live.js.

Owner: BE-1. Contract: docs/CONTRACT.md sections 8.4.4 and 8.11.
"""
from flask import Blueprint, Response, current_app, jsonify

from app import realtime
from app.db import conninfo, query_value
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


@bp.route("/api/ping")
def ping():
    """GET /api/ping -> which GoStartup answers on this address.

    Used by the desktop launcher to notice a GoStartup that is already running
    (for example an older version still answering on port 5000). The database
    name is only told to this computer itself."""
    from app import __version__
    from app.routes.admin import is_local_request
    info = {"app": "GoStartup", "version": __version__}
    if is_local_request():
        info["database"] = current_app.config["DB_NAME"]
    response = jsonify(info)
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/api/events")
def events():
    """GET /api/events -> Server-Sent Events stream of database changes.

    Each message is one PostgreSQL NOTIFY from the trg_realtime_<table> triggers:
        event: change
        data: {"table": "project", "op": "UPDATE"}
    The messages name a table and an operation only (no row data), so the stream
    is open to every visitor. Contract 8.11.
    """
    realtime.hub.start(conninfo(current_app.config))
    stream = realtime.hub.subscribe()
    response = Response(realtime.event_stream(stream), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Accel-Buffering"] = "no"     # no buffering behind a proxy
    return response
