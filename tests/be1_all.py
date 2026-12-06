"""Run every BE-1 test script and print a summary.

Run from the repository root:

    .venv/Scripts/python.exe tests/be1_all.py
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = ["be1_triggers.py", "be1_auth.py", "be1_students.py", "be1_notifications.py",
           "be1_skills.py"]


def main():
    results = []
    for name in SCRIPTS:
        print(f"=== {name}", flush=True)
        start = time.time()
        proc = subprocess.run([sys.executable, os.path.join(HERE, name)],
                              cwd=os.path.dirname(HERE))
        results.append((name, proc.returncode, time.time() - start))
    print("\nSummary")
    for name, code, seconds in results:
        print(f"  {name:24s} {'OK' if code == 0 else 'FAILED':7s} {seconds:5.1f} s")
    failed = [name for name, code, _ in results if code != 0]
    print("ALL BE-1 TESTS PASSED" if not failed else f"FAILED: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
