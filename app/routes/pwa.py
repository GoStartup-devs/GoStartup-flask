"""pwa blueprint: files that make GoStartup an installable web app (PWA).

* ``/sw.js``    the service worker. It is stored in static/js/sw.js but must be
                served from the site root so that its scope covers every page.
* ``/offline``  the page the service worker shows when the network is down.

The web app manifest is a static file (static/manifest.webmanifest).
Contract: docs/CONTRACT.md section 8.10.
"""
import os

from flask import Blueprint, current_app, render_template, send_from_directory

bp = Blueprint("pwa", __name__)


@bp.route("/sw.js")
def service_worker():
    """GET /sw.js - the service worker script, never cached by the browser."""
    response = send_from_directory(os.path.join(current_app.static_folder, "js"), "sw.js",
                                   mimetype="application/javascript", max_age=0)
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Service-Worker-Allowed"] = "/"
    return response


@bp.route("/offline")
def offline():
    """GET /offline - standalone page (no user data) precached by the service worker."""
    response = current_app.make_response(render_template("offline.html"))
    response.headers["Cache-Control"] = "no-cache"
    return response
