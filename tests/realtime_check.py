"""Real-time updates: PostgreSQL trigger -> NOTIFY -> /api/events stream.

    .venv/Scripts/python.exe tests/realtime_check.py      (Windows)
    .venv/bin/python tests/realtime_check.py              (macOS / Linux)

Starts the app on a real local server (database gostartup_dev), opens the
Server-Sent Events stream like a browser does, then changes the database
directly, the way psql or pgAdmin would, and checks what arrives:
  - a committed change arrives as {"table": ..., "op": ...};
  - a rolled-back change sends nothing;
  - a change made through the app (a signed-in student adding an interest)
    arrives too, and is undone afterwards.
Every change is a no-op UPDATE or is reverted, so no test data is left behind.
"""
import json
import os
import queue
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from helpers import make_app  # noqa: E402

import psycopg  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

from app.db import conninfo  # noqa: E402

failures = []


def check(name, condition, detail=""):
    print("  %s  %s%s" % ("PASS" if condition else "FAIL", name,
                          (" - %s" % detail) if detail and not condition else ""))
    if not condition:
        failures.append(name)


def read_stream(url, events, ready):
    """Collect the 'change' events of the stream into a queue (runs in a thread)."""
    with urllib.request.urlopen(url, timeout=60) as response:
        events.put(("content-type", response.headers.get("Content-Type", "")))
        kind = None
        for raw in response:
            line = raw.decode("utf-8").rstrip("\r\n")
            if line.startswith("retry:"):
                ready.set()
            elif line.startswith("event:"):
                kind = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and kind == "change":
                events.put(("change", json.loads(line.split(":", 1)[1])))
            elif line == "":
                kind = None


def wait_for(events, table, seconds=6.0):
    end = time.time() + seconds
    while time.time() < end:
        try:
            kind, value = events.get(timeout=max(0.1, end - time.time()))
        except queue.Empty:
            break
        if kind == "change" and value.get("table") == table:
            return value
    return None


def drain(events, seconds=2.0):
    seen = []
    end = time.time() + seconds
    while time.time() < end:
        try:
            kind, value = events.get(timeout=max(0.1, end - time.time()))
        except queue.Empty:
            break
        if kind == "change":
            seen.append(value)
    return seen


def main():
    app = make_app()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.port
    db = conninfo(app.config)
    print("Server on %s, database %s" % (base, app.config["DB_NAME"]))

    with psycopg.connect(db) as conn:
        count = conn.execute("SELECT count(*) FROM pg_trigger "
                             "WHERE tgname LIKE 'trg_realtime_%%'").fetchone()[0]
    check("16 real-time triggers installed", count == 16, "found %d" % count)

    events, ready = queue.Queue(), threading.Event()
    threading.Thread(target=read_stream, args=(base + "/api/events", events, ready),
                     daemon=True).start()
    check("stream opens", ready.wait(10))
    kind, ctype = events.get(timeout=5)
    check("stream is text/event-stream", ctype.startswith("text/event-stream"), ctype)

    # 1. A change made directly in the database (like psql or pgAdmin)
    with psycopg.connect(db) as conn:
        conn.execute("UPDATE project SET title = title WHERE project_id = 3")
    got = wait_for(events, "project")
    check("committed UPDATE on project arrives", got == {"table": "project", "op": "UPDATE"}, got)

    # 2. A rolled-back change sends nothing
    with psycopg.connect(db) as conn:
        conn.execute("UPDATE skill SET skill_name = skill_name WHERE skill_id = 1")
        conn.rollback()
    seen = drain(events, 2.0)
    check("rolled-back change sends nothing", not [e for e in seen if e.get("table") == "skill"], seen)

    # 3. A change made through the app by a signed-in student
    interest = "Live Update Test %d" % int(time.time())
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user"] = {"kind": "student", "id": 168, "name": "Leo Silva", "email": "leo.silva@aui.ma"}
    try:
        response = client.post("/profile/interests", data={"interest": interest})
        check("student adds an interest through the app", response.status_code in (200, 302),
              response.status_code)
        got = wait_for(events, "student_interest")
        check("the app's INSERT arrives as a live event",
              got == {"table": "student_interest", "op": "INSERT"}, got)
    finally:
        with psycopg.connect(db) as conn:
            conn.execute("DELETE FROM student_interest WHERE student_id = 168 AND interest = %s",
                         (interest,))
    server.shutdown()

    print("RESULT: %s" % ("ALL REAL-TIME CHECKS PASSED" if not failures
                          else "%d FAILED: %s" % (len(failures), ", ".join(failures))))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
