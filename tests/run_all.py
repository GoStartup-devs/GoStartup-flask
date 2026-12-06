"""Run every GoStartup test suite and print one summary.

Run from the repository root (PowerShell or Git Bash):

    .venv/Scripts/python.exe tests/run_all.py            # all suites
    .venv/Scripts/python.exe tests/run_all.py -v         # also show each suite's output

Suites (all on the development database gostartup_dev; each one deletes the
rows it creates):

    check_routes   URL map, templates, static/PWA files, SQL functions, triggers
    be1_all        triggers + auth, profile, directory, notifications, skills
    be2_run_all    projects, applications, dashboards, insights
    fe1_render     FE-1 templates with sample contexts (+ CSS vocabulary)
    fe1_routes     FE-1 pages through the real routes
    fe2_render     FE-2 templates with sample contexts
    fe2_routes     FE-2 pages and project workflow through the real routes
    realtime_check live updates: database change -> NOTIFY -> /api/events stream
    admin_check    Database section: add, edit, delete rows from the browser (local only)

At the end it checks that no test rows were left in gostartup_dev.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

SUITES = ["check_routes", "be1_all", "be2_run_all", "fe1_render", "fe1_routes",
          "fe2_render", "fe2_routes", "realtime_check", "admin_check"]

# Naming conventions of the test data (docs/CONTRACT.md section 10)
LEFTOVER_CHECKS = [
    ("test students", "SELECT COUNT(*) AS n FROM student WHERE email LIKE %s", "test.%@aui.ma"),
    ("test projects", "SELECT COUNT(*) AS n FROM project WHERE title LIKE %s", "TEST %"),
    ("test notifications", "SELECT COUNT(*) AS n FROM notification WHERE content LIKE %s",
     '%"TEST %'),
]


def run_suite(name, verbose):
    start = time.time()
    proc = subprocess.run([sys.executable, os.path.join(HERE, name + ".py")], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    seconds = time.time() - start
    output = (proc.stdout or "") + (proc.stderr or "")
    if verbose or proc.returncode != 0:
        print(output.rstrip())
    lines = [line for line in output.strip().splitlines() if line.strip()]
    return proc.returncode, seconds, (lines[-1].strip() if lines else "")


def main():
    verbose = "-v" in sys.argv[1:]
    results = []
    for name in SUITES:
        print(f"=== {name}", flush=True)
        code, seconds, last = run_suite(name, verbose)
        results.append((name, code, seconds, last))
        print(f"    {'OK' if code == 0 else 'FAILED'} in {seconds:.1f} s - {last}", flush=True)

    leftovers = []
    try:
        from helpers import dev_sql
        for label, query, pattern in LEFTOVER_CHECKS:
            count = dev_sql(query, (pattern,))[0]["n"]
            if count:
                leftovers.append(f"{count} {label}")
    except Exception as exc:  # noqa: BLE001
        leftovers.append(f"leftover check failed: {exc}")

    print("\nSummary")
    print("-------")
    total = 0.0
    for name, code, seconds, _ in results:
        total += seconds
        print(f"  {name:14s} {'OK' if code == 0 else 'FAILED':7s} {seconds:6.1f} s")
    print(f"  {'total':14s} {'':7s} {total:6.1f} s")
    print(f"  leftover test rows: {', '.join(leftovers) if leftovers else 'none'}")

    failed = [name for name, code, _, _ in results if code != 0]
    if failed or leftovers:
        print("\nRESULT: FAILED " + ", ".join(failed + leftovers))
        return 1
    print(f"\nRESULT: ALL {len(SUITES)} SUITES PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
