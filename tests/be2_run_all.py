"""Run every BE-2 test script and print a summary.

Run from the repository root:
    .venv/Scripts/python.exe tests/be2_run_all.py
(set BE2_STUB_TEMPLATES=1 to test the routes with stub templates)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import be2_test_applications  # noqa: E402
import be2_test_pages  # noqa: E402
import be2_test_projects  # noqa: E402


def main():
    failures = 0
    for module in (be2_test_pages, be2_test_projects, be2_test_applications):
        failures += module.main()
    print("ALL BE-2 TESTS PASSED" if failures == 0 else f"{failures} BE-2 TEST(S) FAILED")
    return failures


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
