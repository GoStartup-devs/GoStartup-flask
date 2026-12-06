"""Skeleton / integration check (owner: Supervisor).

Run from the repository root:

    .venv/Scripts/python.exe tests/check_routes.py

It prints the URL map, compares it with the endpoints of docs/CONTRACT.md
section 8, checks that every contract template exists, checks the database
connection (gostartup_dev) and the SQL functions, and requests GET /.
Exit code 0 when everything is fine.
"""
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

from helpers import dev_sql, make_app  # noqa: E402

# endpoint -> (rule, methods)  (CONTRACT.md section 8)
EXPECTED = {
    "main.index": ("/", {"GET"}),
    "main.dashboard": ("/dashboard", {"GET"}),
    "auth.login": ("/login", {"GET", "POST"}),
    "auth.register": ("/register", {"GET", "POST"}),
    "auth.logout": ("/logout", {"POST"}),
    "students.profile": ("/profile", {"GET"}),
    "students.update_info": ("/profile/info", {"POST"}),
    "students.save_skill": ("/profile/skills", {"POST"}),
    "students.delete_skill": ("/profile/skills/<int:skill_id>/delete", {"POST"}),
    "students.add_interest": ("/profile/interests", {"POST"}),
    "students.delete_interest": ("/profile/interests/delete", {"POST"}),
    "students.directory": ("/students", {"GET"}),
    "students.view": ("/students/<int:student_id>", {"GET"}),
    "students.endorse": ("/students/<int:student_id>/endorse", {"POST"}),
    "notifications.list": ("/notifications", {"GET"}),
    "notifications.mark_read": ("/notifications/<int:notif_no>/read", {"POST"}),
    "notifications.mark_all_read": ("/notifications/read-all", {"POST"}),
    "api.unread_count": ("/api/notifications/unread-count", {"GET"}),
    "api.events": ("/api/events", {"GET"}),
    "api.ping": ("/api/ping", {"GET"}),
    "admin.index": ("/admin", {"GET"}),
    "admin.table_rows": ("/admin/<table>", {"GET"}),
    "admin.new_row": ("/admin/<table>/new", {"GET", "POST"}),
    "admin.edit_row": ("/admin/<table>/edit", {"GET", "POST"}),
    "admin.delete_row": ("/admin/<table>/delete", {"POST"}),
    "skills.catalog": ("/skills", {"GET"}),
    "projects.list": ("/projects", {"GET"}),
    "projects.detail": ("/projects/<int:project_id>", {"GET"}),
    "projects.new": ("/projects/new", {"GET", "POST"}),
    "projects.edit": ("/projects/<int:project_id>/edit", {"GET", "POST"}),
    "projects.manage": ("/projects/<int:project_id>/manage", {"GET"}),
    "projects.accept": ("/projects/<int:project_id>/applications/<int:student_id>/accept", {"POST"}),
    "projects.reject": ("/projects/<int:project_id>/applications/<int:student_id>/reject", {"POST"}),
    "projects.create_team": ("/projects/<int:project_id>/teams", {"POST"}),
    "projects.remove_member": ("/projects/<int:project_id>/members/<int:student_id>/remove", {"POST"}),
    "applications.apply": ("/projects/<int:project_id>/apply", {"POST"}),
    "applications.mine": ("/applications", {"GET"}),
    "applications.withdraw": ("/applications/<int:project_id>/withdraw", {"POST"}),
    "insights.index": ("/insights", {"GET"}),
    "pwa.service_worker": ("/sw.js", {"GET"}),
    "pwa.offline": ("/offline", {"GET"}),
}

TEMPLATES = [
    "base.html", "_macros.html", "index.html", "dashboard.html", "dashboard_faculty.html",
    "auth/login.html", "auth/register.html",
    "students/profile.html", "students/directory.html", "students/view.html",
    "notifications/list.html", "skills/catalog.html", "errors/error.html",
    "projects/list.html", "projects/detail.html", "projects/form.html",
    "projects/manage.html", "projects/_project_card.html",
    "applications/mine.html", "insights/index.html", "offline.html",
]

STATIC = ["css/style.css", "css/projects.css", "js/app.js", "js/projects.js", "js/sw.js", "js/live.js",
          "manifest.webmanifest", "img/logo.svg", "img/logo-light.svg",
          "img/icons/icon-192.png", "img/icons/icon-512.png",
          "img/icons/icon-maskable-192.png", "img/icons/icon-maskable-512.png",
          "img/icons/apple-touch-icon.png"]

SQL_FUNCTIONS = ["next_notif_no", "project_match_score", "student_qualifies",
                 "notify_matching_students", "notify_student_matches"]

TRIGGERS = ["trg_application_created", "trg_application_guard", "trg_application_status",
            "trg_application_withdrawn", "trg_endorsement_created", "trg_membership_created",
            "trg_membership_removed", "trg_project_reopened", "trg_requirement_match",
            "trg_student_skill_match"] + [
            # real-time updates (LISTEN/NOTIFY), one per table
            "trg_realtime_" + t for t in (
                "student", "student_interest", "skill", "student_skill", "sponsor", "faculty",
                "organization", "project", "student_project", "startup_project",
                "project_requirement", "application", "team", "membership", "notification",
                "endorsement")]


def main():
    problems = []
    app = make_app()

    print("URL map")
    print("-------")
    rules = sorted(app.url_map.iter_rules(), key=lambda r: r.rule)
    for rule in rules:
        methods = ",".join(sorted(m for m in rule.methods if m not in ("HEAD", "OPTIONS")))
        print(f"  {rule.endpoint:32s} {methods:9s} {rule.rule}")

    actual = {r.endpoint: (r.rule, set(r.methods) - {"HEAD", "OPTIONS"})
              for r in app.url_map.iter_rules() if r.endpoint != "static"}
    for endpoint, (rule, methods) in EXPECTED.items():
        if endpoint not in actual:
            problems.append(f"missing endpoint {endpoint}")
        elif actual[endpoint] != (rule, methods):
            problems.append(f"{endpoint}: expected {rule} {sorted(methods)}, "
                            f"found {actual[endpoint][0]} {sorted(actual[endpoint][1])}")
    for endpoint in actual:
        if endpoint not in EXPECTED:
            problems.append(f"endpoint not in contract: {endpoint}")

    for name in TEMPLATES:
        if not os.path.exists(os.path.join(ROOT, "app", "templates", name)):
            problems.append(f"missing template {name}")
    for name in STATIC:
        if not os.path.exists(os.path.join(ROOT, "app", "static", name)):
            problems.append(f"missing static file {name}")

    print("\nDatabase")
    print("--------")
    try:
        row = dev_sql("SELECT current_database() AS db, "
                      "(SELECT COUNT(*) FROM student) AS students")[0]
        print(f"  connected to {row['db']} ({row['students']} students)")
        found = {r["proname"] for r in dev_sql(
            "SELECT proname FROM pg_proc WHERE proname = ANY(%s)", (SQL_FUNCTIONS,))}
        for fn in SQL_FUNCTIONS:
            print(f"  function {fn:26s} {'ok' if fn in found else 'MISSING'}")
            if fn not in found:
                problems.append(f"missing SQL function {fn}")
        triggers = {t["tgname"] for t in dev_sql(
            "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")}
        for trg in TRIGGERS:
            print(f"  trigger  {trg:26s} {'ok' if trg in triggers else 'MISSING'}")
            if trg not in triggers:
                problems.append(f"missing trigger {trg}")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"database check failed: {exc}")

    print("\nHTTP")
    print("----")
    client = app.test_client()
    resp = client.get("/")
    print(f"  GET / -> {resp.status_code}")
    if resp.status_code != 200:
        problems.append(f"GET / returned {resp.status_code}")
    resp = client.get("/this-page-does-not-exist")
    print(f"  GET /this-page-does-not-exist -> {resp.status_code}")
    if resp.status_code != 404:
        problems.append("404 handler not working")
    resp = client.get("/sw.js")
    print(f"  GET /sw.js -> {resp.status_code} {resp.mimetype} "
          f"Service-Worker-Allowed={resp.headers.get('Service-Worker-Allowed')}")
    if resp.status_code != 200 or "javascript" not in resp.mimetype:
        problems.append("service worker not served at /sw.js")
    resp = client.get("/static/manifest.webmanifest")
    try:
        manifest = json.loads(resp.get_data(as_text=True))
        ok = manifest.get("start_url") and manifest.get("icons") and resp.status_code == 200
    except ValueError:
        ok = False
    print(f"  GET /static/manifest.webmanifest -> {resp.status_code} {resp.mimetype}")
    if not ok:
        problems.append("manifest missing or invalid")

    # Install option: offered in browsers and on phones, never in the desktop app
    # (desktop/launcher.py opens its window on "/?client=desktop", see app/__init__.py).
    web = app.test_client().get("/projects").get_data(as_text=True)
    desktop = app.test_client()
    first = desktop.get("/projects?client=desktop&status=open")
    cookie = first.headers.get("Set-Cookie", "")
    page = desktop.get("/projects").get_data(as_text=True)
    print(f"  GET /projects?client=desktop -> {first.status_code} {first.headers.get('Location')} "
          f"cookie={'gostartup_client=desktop' in cookie}")
    if not (first.status_code == 302 and first.headers.get("Location", "").endswith("/projects?status=open")
            and "gostartup_client=desktop" in cookie):
        problems.append("desktop marker not remembered or not redirected to the clean address")
    if 'rel="manifest"' not in web or "data-install-app" not in web:
        problems.append("browser pages must keep the manifest and the install item")
    if 'rel="manifest"' in page or "data-install-app" in page or 'data-client="desktop"' not in page:
        problems.append("desktop-app pages must not offer to install the app")

    # A session whose account is gone (database re-created, row deleted, other database)
    # is signed out with a message instead of a 404 on the dashboard.
    for kind, missing_id in (("student", 987654), ("faculty", 987654)):
        stale = app.test_client()
        with stale.session_transaction() as sess:
            sess["user"] = {"kind": kind, "id": missing_id, "name": "Ghost User", "email": "ghost@aui.ma"}
        resp = stale.get("/dashboard")
        follow = stale.get(resp.headers.get("Location", "/login")).get_data(as_text=True)
        print(f"  stale {kind} session: GET /dashboard -> {resp.status_code} {resp.headers.get('Location')}")
        if resp.status_code != 302 or "/login" not in resp.headers.get("Location", ""):
            problems.append(f"stale {kind} session should be redirected to sign in, got {resp.status_code}")
        if "no longer in this database" not in follow:
            problems.append(f"stale {kind} session: sign-in page should explain the sign-out")
        with stale.session_transaction() as sess:
            if "user" in sess:
                problems.append(f"stale {kind} session was not cleared")
    stale = app.test_client()
    with stale.session_transaction() as sess:
        sess["user"] = {"kind": "student", "id": 987654, "name": "Ghost User", "email": "ghost@aui.ma"}
    resp = stale.post("/profile/interests", data={"interest": "Ghost"})
    print(f"  stale student session: POST /profile/interests -> {resp.status_code} {resp.headers.get('Location')}")
    if resp.status_code != 302 or "/login" not in resp.headers.get("Location", ""):
        problems.append(f"stale session POST should be redirected to sign in, got {resp.status_code}")

    print()
    if problems:
        print("PROBLEMS:")
        for p in problems:
            print("  - " + p)
        return 1
    print(f"OK: {len(EXPECTED)} contract endpoints, {len(TEMPLATES)} templates, "
          f"{len(STATIC)} static files, {len(SQL_FUNCTIONS)} SQL functions, "
          f"{len(TRIGGERS)} triggers.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
