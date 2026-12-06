"""Smoke test of the GoStartup desktop app (packaged or from the source code).

    python tests/smoke_desktop.py dist/GoStartup.exe     # packaged app (Windows)
    python tests/smoke_desktop.py dist/GoStartup         # packaged app (macOS, Linux)
    python tests/smoke_desktop.py source                 # python -m desktop.launcher

It starts the app with a temporary settings file that points at a throwaway
database "gostartup_smoke", so the app itself creates that database from the
bundled SQL scripts (no psql involved). Then it loads pages, signs in as the
demo student 168, stops the app by pressing Enter in its console, and drops the
database. The PostgreSQL server comes from the usual libpq variables PGHOST,
PGPORT, PGUSER and PGPASSWORD (default localhost / 5432 / postgres / postgres).
Used by .github/workflows/build.yml on Windows, macOS and Linux.
"""
import http.cookiejar
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

import psycopg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = "gostartup_smoke"
SERVER = dict(host=os.environ.get("PGHOST", "localhost"), port=int(os.environ.get("PGPORT", "5432")),
              user=os.environ.get("PGUSER", "postgres"), password=os.environ.get("PGPASSWORD", "postgres"))
failures = []


def check(name, condition, detail=""):
    print("  %s  %s%s" % ("PASS" if condition else "FAIL", name, (" - " + detail) if detail and not condition else ""))
    if not condition:
        failures.append(name)


def drop_database():
    with psycopg.connect(dbname="postgres", autocommit=True, **SERVER) as conn:
        conn.execute("DROP DATABASE IF EXISTS %s" % DB)


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "source"
    if target == "source":
        command = [sys.executable, "-m", "desktop.launcher"]
    else:
        command = [os.path.abspath(target)]
    drop_database()

    work = tempfile.mkdtemp(prefix="gostartup_smoke_")
    settings = os.path.join(work, "settings.env")
    with open(settings, "w", encoding="utf-8") as f:
        f.write("DB_HOST=%s\nDB_PORT=%s\nDB_NAME=%s\nDB_USER=%s\nDB_PASSWORD=\"%s\"\nSECRET_KEY=smoke\n"
                % (SERVER["host"], SERVER["port"], DB, SERVER["user"], SERVER["password"]))
    log_path = os.path.join(work, "app.log")
    env = dict(os.environ)
    # webbrowser.open() runs $BROWSER: point it at a program that does nothing visible
    env["BROWSER"] = "where.exe" if sys.platform.startswith("win") else "true"
    print("Starting: %s" % " ".join(command))
    with open(log_path, "w", encoding="utf-8") as log:
        proc = subprocess.Popen(command + ["--settings", settings, "--browser", "--port", "5480"],
                                cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=log,
                                stderr=subprocess.STDOUT, text=True)
    try:
        url = None
        for _ in range(180):                      # first start creates the database
            with open(log_path, encoding="utf-8", errors="replace") as f:
                match = re.search(r"running at (http://127\.0\.0\.1:\d+/)", f.read())
            if match:
                url = match.group(1)
                break
            if proc.poll() is not None:
                break
            time.sleep(1)
        check("app starts and creates the database", url is not None)
        if url:
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

            def get(path):
                with opener.open(url.rstrip("/") + path, timeout=30) as r:
                    return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8", "replace")

            for path in ("/", "/projects/3", "/insights", "/skills"):
                status, _, _ = get(path)
                check("GET %s" % path, status == 200, str(status))
            status, _, body = get("/projects")
            check("GET /projects lists open projects", status == 200 and "open projects" in body)
            status, ctype, _ = get("/sw.js")
            check("service worker served", status == 200 and "javascript" in ctype, ctype)
            status, ctype, _ = get("/static/manifest.webmanifest")
            check("web app manifest served", status == 200, ctype)
            with opener.open(url + "api/events", timeout=30) as r:   # live updates stream
                first = r.readline().decode("utf-8", "replace")
                check("live-update stream (/api/events) answers",
                      r.headers.get("Content-Type", "").startswith("text/event-stream")
                      and first.startswith("retry:"), first)

            status, _, body = get("/login")
            token = re.search(r'name="csrf_token" value="([^"]+)"', body)
            check("sign-in page has a CSRF token", token is not None)
            if token:
                data = urllib.parse.urlencode({"csrf_token": token.group(1), "email": "leo.silva@aui.ma",
                                               "kind": "student", "next": ""}).encode()
                with opener.open(url + "login", data=data, timeout=30) as r:
                    final_url, body = r.geturl(), r.read().decode("utf-8", "replace")
                check("demo student 168 signs in", final_url.endswith("/dashboard") and "Leo" in body,
                      final_url)
                status, _, body = get("/notifications")
                check("notifications page (trigger data)", status == 200, str(status))

        if proc.poll() is None:
            proc.stdin.write("\n")                # "Press Enter here to quit"
            proc.stdin.flush()
        try:
            code = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            code = "timeout"
        check("app stops cleanly when Enter is pressed", code == 0, "exit code %s" % code)
    finally:
        if proc.poll() is None:
            proc.kill()
        with open(log_path, encoding="utf-8", errors="replace") as f:
            print("----- app console -----")
            print(f.read().strip())
            print("-----------------------")
        drop_database()

    print("RESULT: %s" % ("ALL SMOKE CHECKS PASSED" if not failures else "%d FAILED: %s" % (len(failures), ", ".join(failures))))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
