"""Database section (app/routes/admin.py): add, edit and delete from the browser.

    .venv/Scripts/python.exe tests/admin_check.py      (Windows)
    .venv/bin/python tests/admin_check.py              (macOS / Linux)

Runs on gostartup_dev through the Flask test client and removes every row it adds.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from helpers import dev_sql, make_app  # noqa: E402

failures = []
TEST_EMAIL = "admin.check.test@aui.ma"
TEST_SKILL = "Admin Check Test Skill"


def check(name, condition, detail=""):
    print("  %s  %s%s" % ("PASS" if condition else "FAIL", name,
                          (" - %s" % detail) if detail and not condition else ""))
    if not condition:
        failures.append(name)


def cleanup():
    dev_sql("DELETE FROM student WHERE email = %s", (TEST_EMAIL,))   # cascades to its rows
    dev_sql("DELETE FROM skill WHERE skill_name = %s", (TEST_SKILL,))
    dev_sql("DELETE FROM team WHERE team_name = 'Admin Check Team'")


def main():
    cleanup()
    app = make_app()
    local = app.test_client()
    remote = app.test_client()
    remote.environ_base["REMOTE_ADDR"] = "10.20.30.40"

    # --- access -------------------------------------------------------------------
    page = local.get("/admin")
    check("local computer opens /admin", page.status_code == 200, page.status_code)
    check("Database link in the header on this computer", 'href="/admin"' in local.get("/projects").get_data(as_text=True))
    check("network device gets 403 on /admin", remote.get("/admin").status_code == 403)
    check("network device cannot add rows", remote.post("/admin/student/new", data={}).status_code == 403)
    check("no Database link for network devices", 'href="/admin"' not in remote.get("/projects").get_data(as_text=True))
    check("unknown table -> 404", local.get("/admin/no_such_table").status_code == 404)

    tables = [r["relname"] for r in dev_sql("SELECT relname FROM pg_class c JOIN pg_namespace n "
                                             "ON n.oid = c.relnamespace WHERE nspname = 'public' "
                                             "AND relkind = 'r' ORDER BY relname")]
    bad = [t for t in tables if local.get("/admin/%s" % t).status_code != 200
           or local.get("/admin/%s/new" % t).status_code != 200]
    check("all %d tables: rows page and add form open" % len(tables), not bad, bad)

    try:
        # --- add a student (key left empty -> next number) -------------------------
        before = dev_sql("SELECT MAX(student_id) AS m FROM student")[0]["m"]
        r = local.post("/admin/student/new", data={"student_id": "", "first_name": "Admin",
                                                    "last_name": "Check", "email": TEST_EMAIL,
                                                    "birth_date": "2004-04-04"})
        row = dev_sql("SELECT student_id FROM student WHERE email = %s", (TEST_EMAIL,))
        check("add a student from the browser", r.status_code == 302 and len(row) == 1, r.status_code)
        sid = row[0]["student_id"] if row else None
        check("empty key gets the next number", sid == before + 1, (sid, before))

        # --- PostgreSQL rules are enforced and explained --------------------------
        r = local.post("/admin/student/new", data={"first_name": "Bad", "last_name": "Email",
                                                    "email": "bad@gmail.com", "birth_date": "2004-01-01"})
        text = r.get_data(as_text=True)
        check("CHECK rule refuses a non-AUI email", r.status_code == 400 and "chk_student_email" in text)
        check("the form keeps what was typed", "bad@gmail.com" in text)

        # --- edit and search ------------------------------------------------------
        r = local.post("/admin/student/edit?student_id=%d" % sid,
                       data={"first_name": "Edited", "last_name": "Check", "email": TEST_EMAIL,
                             "birth_date": "2004-04-04"})
        name = dev_sql("SELECT first_name FROM student WHERE student_id = %s", (sid,))[0]["first_name"]
        check("edit a row", r.status_code == 302 and name == "Edited", (r.status_code, name))
        found = local.get("/admin/student?q=admin.check.test").get_data(as_text=True)
        check("search finds the row", TEST_EMAIL in found)

        # --- foreign keys, composite keys, per-scope numbering ---------------------
        r = local.post("/admin/skill/new", data={"skill_name": TEST_SKILL, "category": "Testing",
                                                  "parent_skill_id": "3"})
        skill = dev_sql("SELECT skill_id FROM skill WHERE skill_name = %s", (TEST_SKILL,))
        check("add a skill with a parent skill", r.status_code == 302 and len(skill) == 1)
        if skill:
            r = local.post("/admin/student_skill/new", data={"student_id": str(sid),
                                                             "skill_id": str(skill[0]["skill_id"]),
                                                             "proficiency": "4"})
            check("add a student skill (composite key, two foreign keys)", r.status_code == 302, r.status_code)
            r = local.post("/admin/student_skill/new", data={"student_id": str(sid),
                                                             "skill_id": str(skill[0]["skill_id"]),
                                                             "proficiency": "9"})
            check("proficiency 9 refused by its CHECK rule", r.status_code == 400)
        r = local.post("/admin/notification/new", data={"student_id": str(sid), "notif_no": "",
                                                         "type": "system", "content": "Admin check",
                                                         "is_read": "0", "created_at": "2026-12-06"})
        notes = dev_sql("SELECT notif_no FROM notification WHERE student_id = %s", (sid,))
        check("notification number counts per student", r.status_code == 302 and
              [n["notif_no"] for n in notes] == [1], (r.status_code, notes))
        r = local.post("/admin/team/new", data={"project_id": "3", "team_no": "", "team_name": "Admin Check Team"})
        teams = dev_sql("SELECT team_no, (SELECT MAX(team_no) FROM team WHERE project_id = 3) AS top "
                        "FROM team WHERE team_name = 'Admin Check Team'")
        check("team number counts per project", r.status_code == 302 and teams and teams[0]["team_no"] == teams[0]["top"])

        # --- triggers still apply ----------------------------------------------------
        completed = dev_sql("SELECT project_id FROM project WHERE status = 'completed' LIMIT 1")[0]["project_id"]
        r = local.post("/admin/application/new", data={"student_id": str(sid), "project_id": str(completed),
                                                        "status": "pending", "applied_on": "2026-12-06"})
        check("trigger trg_application_guard refuses an application to a completed project",
              r.status_code == 400 and "PostgreSQL refused" in r.get_data(as_text=True))

        # --- delete ---------------------------------------------------------------
        r = local.post("/admin/student/delete", data={"student_id": str(sid)})
        left = dev_sql("SELECT COUNT(*) AS n FROM student WHERE student_id = %s", (sid,))[0]["n"]
        check("delete a row (cascades to its skills and notifications)", r.status_code == 302 and left == 0)
    finally:
        cleanup()

    print("RESULT: %s" % ("ALL DATABASE-SECTION CHECKS PASSED" if not failures
                          else "%d FAILED: %s" % (len(failures), ", ".join(failures))))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
