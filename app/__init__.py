"""GoStartup - Flask application factory.

CSC 3326 Database Systems, Fall 2026, Team 11.
"""
import mimetypes
from datetime import date

from flask import Flask, g, render_template
from werkzeug.exceptions import HTTPException

from config import Config


ERROR_TEXTS = {
    400: ("Bad request", "The request could not be understood. Please go back and try again."),
    403: ("Access denied", "You do not have permission to view this page."),
    404: ("Page not found", "The page you are looking for does not exist or was moved."),
    405: ("Method not allowed", "This address cannot be used that way."),
    500: ("Something went wrong", "An unexpected error occurred on our side. Please try again later."),
}


# The web app manifest must be served as JSON (not every OS knows the extension).
mimetypes.add_type("application/manifest+json", ".webmanifest")


def create_app(test_config=None):
    """Create and configure the app.

    ``test_config`` (dict) overrides configuration values, e.g.
    ``create_app({"DB_NAME": "gostartup_dev", "CSRF_ENABLED": False})``.
    """
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    from app import db
    db.init_app(app)

    _register_request_hooks(app)
    _register_template_helpers(app)
    _register_error_handlers(app)
    _register_blueprints(app)
    return app


def _register_request_hooks(app):
    from app.security import load_current_user, validate_csrf

    @app.before_request
    def _before_request():
        load_current_user()
        validate_csrf()

    @app.after_request
    def _html_cache_headers(response):
        """Pages of a signed-in user must never be stored by the browser or the
        service worker (static/js/sw.js stores only pages without "private" or
        "no-store"); public pages may be kept for offline use but revalidated."""
        if response.mimetype == "text/html" and "Cache-Control" not in response.headers:
            if g.get("user"):
                response.headers["Cache-Control"] = "private, no-store"
            else:
                response.headers["Cache-Control"] = "no-cache"
        return response


def _unread_count():
    """Unread notifications of the signed-in student (0 otherwise or on error)."""
    user = g.get("user")
    if not user or user.get("kind") != "student":
        return 0
    try:
        from app.db import query_value
        return query_value(
            "SELECT COUNT(*) FROM notification WHERE student_id = %s AND is_read = 0",
            (user["id"],), default=0)
    except Exception:  # never break page rendering because of the badge
        return 0


def _register_template_helpers(app):
    from app.filters import register_filters
    from app.security import csrf_token

    register_filters(app)
    # A Jinja *global* (not only a context variable) so that macros imported
    # without context can call csrf_token() too.
    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True

    @app.context_processor
    def _inject_globals():
        return {
            "current_user": g.get("user"),
            "unread_count": _unread_count(),
            "today": date.today(),
        }


def _register_error_handlers(app):
    def render_error(code, message=None):
        title, default_message = ERROR_TEXTS.get(code, ERROR_TEXTS[500])
        return render_template("errors/error.html", code=code, title=title,
                               message=message or default_message), code

    @app.errorhandler(HTTPException)
    def _http_error(exc):
        code = exc.code or 500
        message = None
        # abort(403, description="...") passes a custom message; ignore
        # Werkzeug's long default descriptions.
        if exc.description and exc.description != type(exc).description:
            message = exc.description
        if code not in ERROR_TEXTS:
            return exc
        return render_error(code, message)

    @app.errorhandler(500)
    def _server_error(exc):
        return render_error(500)


def _register_blueprints(app):
    from app.routes import (api, applications, auth, insights, main, notifications,
                            projects, pwa, skills, students)

    for module in (main, auth, students, notifications, api, skills,
                   projects, applications, insights, pwa):
        app.register_blueprint(module.bp)
