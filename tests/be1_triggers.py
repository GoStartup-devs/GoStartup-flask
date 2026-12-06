"""BE-1 tests of the PostgreSQL functions and triggers
(database/team_11_triggers_and_functions.sql) on gostartup_dev.

Run from the repository root:

    .venv/Scripts/python.exe tests/be1_triggers.py

Almost every test runs inside a transaction that is rolled back. The deferred
requirement trigger is fired with SET CONSTRAINTS ... IMMEDIATE, except in
test_deferred_trigger_fires_at_commit, which really commits a TEST project and
deletes it at the end.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from be1_common import Checker, cleanup_test_rows, dev_sql, make_app  # noqa: E402
from app.db import conninfo  # noqa: E402

ck = Checker("be1_triggers")
INFO = conninfo(make_app().config)

# Project ids far above the data, so that rolled-back test rows never block the
# MAX + 1 keys used by the application in other sessions.
TEST_PROJECT = 990001
CREATOR = 821
LEO = 168

FUNCTIONS = ["next_notif_no", "project_match_score", "student_qualifies",
             "notify_matching_students", "notify_student_matches",
             "trg_fn_requirement_match", "trg_fn_project_reopened",
             "trg_fn_student_skill_match", "trg_fn_application_guard",
             "trg_fn_application_created", "trg_fn_application_status",
             "trg_fn_application_withdrawn", "trg_fn_membership_created",
             "trg_fn_membership_removed", "trg_fn_endorsement_created"]
TRIGGERS = {"trg_requirement_match": "project_requirement",
            "trg_project_reopened": "project",
            "trg_student_skill_match": "student_skill",
            "trg_application_guard": "application",
            "trg_application_created": "application",
            "trg_application_status": "application",
            "trg_application_withdrawn": "application",
            "trg_membership_created": "membership",
            "trg_membership_removed": "membership",
            "trg_endorsement_created": "endorsement"}
INDEXES = ["idx_student_skill_skill_id_proficiency", "idx_project_requirement_skill_id",
           "idx_project_creator_id", "idx_project_status_deadline", "idx_project_sponsor_id",
           "idx_application_project_id_status", "idx_membership_student_id",
           "idx_membership_project_id_team_no", "idx_notification_student_id_is_read",
           "idx_notification_related_project_id_type", "idx_endorsement_student_id_skill_id",
           "idx_skill_parent_skill_id"]


class Tx:
    """``with Tx() as cur:`` - a cursor in a transaction that is always rolled back."""

    def __enter__(self):
        self.conn = psycopg.connect(INFO, row_factory=dict_row)
        self.cur = self.conn.cursor()
        return self.cur

    def __exit__(self, *exc):
        self.conn.rollback()
        self.conn.close()
        return False


def one(cur, sql, params=None):
    cur.execute(sql, params)
    row = cur.fetchone()
    return None if row is None else next(iter(row.values()))


def make_project(cur, project_id=TEST_PROJECT, status="open", deadline_days=30,
                 requirements=((4, 3, 1), (13, 2, 1), (40, 3, 0)), title="TEST BE1 Project"):
    """Insert a project the way projects.new does (subtype, requirements, team 1,
    creator membership)."""
    cur.execute("INSERT INTO project (project_id, title, description, deadline, status, "
                "                     project_type, creator_id, sponsor_id) "
                "VALUES (%s, %s, NULL, CURRENT_DATE + %s, %s, 'student', %s, NULL)",
                (project_id, title, deadline_days, status, CREATOR))
    cur.execute("INSERT INTO student_project (project_id, course_name) VALUES (%s, 'CSC 3326')",
                (project_id,))
    for skill_id, level, mandatory in requirements:
        cur.execute("INSERT INTO project_requirement (project_id, skill_id, min_proficiency, "
                    "                                 is_mandatory) VALUES (%s, %s, %s, %s)",
                    (project_id, skill_id, level, mandatory))
    cur.execute("INSERT INTO team (project_id, team_no, team_name) VALUES (%s, 1, 'Core')",
                (project_id,))
    cur.execute("INSERT INTO membership (project_id, student_id, team_no, role, joined_at) "
                "VALUES (%s, %s, 1, 'Project Lead', CURRENT_DATE)", (project_id, CREATOR))


def match_count(cur, project_id=TEST_PROJECT):
    return one(cur, "SELECT COUNT(*) FROM notification "
                    "WHERE type = 'match' AND related_project_id = %s", (project_id,))


def qualifying_set(cur, project_id=TEST_PROJECT):
    cur.execute("SELECT s.student_id FROM student AS s "
                "WHERE s.student_id <> %s AND student_qualifies(s.student_id, %s)",
                (CREATOR, project_id))
    return {r["student_id"] for r in cur.fetchall()}


def notified_set(cur, project_id=TEST_PROJECT):
    cur.execute("SELECT n.student_id FROM notification AS n "
                "WHERE n.type = 'match' AND n.related_project_id = %s", (project_id,))
    return [r["student_id"] for r in cur.fetchall()]


def view_text(cur, student_id, project_id, ntype):
    cur.execute("SELECT nm.content, nm.is_read FROM notification_message AS nm "
                "WHERE nm.student_id = %s AND nm.related_project_id = %s AND nm.type = %s",
                (student_id, project_id, ntype))
    return cur.fetchall()


def raises(cur, sql, params, expected_message):
    """Run sql in a savepoint; True when it fails with check_violation and the
    expected message."""
    cur.execute("SAVEPOINT sp")
    try:
        cur.execute(sql, params)
    except psycopg.errors.CheckViolation as exc:
        cur.execute("ROLLBACK TO SAVEPOINT sp")
        return exc.diag.message_primary == expected_message or exc.diag.message_primary
    cur.execute("ROLLBACK TO SAVEPOINT sp")
    return False


# --------------------------------------------------------------------------

def test_objects_installed():
    ck.section("functions, triggers and indexes are installed")
    found = {r["proname"] for r in dev_sql("SELECT proname FROM pg_proc WHERE proname = ANY(%s)",
                                           (FUNCTIONS,))}
    for fn in FUNCTIONS:
        ck.check(fn in found, f"function {fn} installed")
    rows = dev_sql("SELECT tgname, tgrelid::regclass::text AS tbl, tgdeferrable, tginitdeferred "
                   "FROM pg_trigger WHERE NOT tgisinternal")
    triggers = {r["tgname"]: r for r in rows}
    for name, table in TRIGGERS.items():
        if ck.check(name in triggers, f"trigger {name} installed"):
            ck.check(triggers[name]["tbl"] == table, f"trigger {name} on {table}",
                     triggers[name]["tbl"])
    req = triggers.get("trg_requirement_match")
    ck.check(req and req["tgdeferrable"] and req["tginitdeferred"],
             "trg_requirement_match is DEFERRABLE INITIALLY DEFERRED")
    idx = {r["indexname"] for r in dev_sql("SELECT indexname FROM pg_indexes "
                                           "WHERE schemaname = 'public'")}
    for name in INDEXES:
        ck.check(name in idx, f"index {name} exists")


def test_functions():
    ck.section("matching functions")
    with Tx() as cur:
        make_project(cur)
        ck.check(one(cur, "SELECT project_match_score(%s, %s)", (LEO, TEST_PROJECT)) == 100,
                 "Leo meets 3/3 requirements -> score 100")
        ck.check(one(cur, "SELECT student_qualifies(%s, %s)", (LEO, TEST_PROJECT)) is True,
                 "Leo qualifies")
        ck.check(one(cur, "SELECT project_match_score(NULL, %s)", (TEST_PROJECT,)) is None,
                 "STRICT: NULL student -> NULL score")
        ck.check(one(cur, "SELECT student_qualifies(NULL, %s)", (TEST_PROJECT,)) is None,
                 "STRICT: NULL student -> NULL qualifies")
        # a project without requirements
        cur.execute("INSERT INTO project VALUES (%s, 'TEST BE1 Empty', NULL, CURRENT_DATE + 5, "
                    "'open', 'student', %s, NULL)", (TEST_PROJECT + 1, CREATOR))
        ck.check(one(cur, "SELECT project_match_score(%s, %s)", (LEO, TEST_PROJECT + 1)) is None,
                 "no requirement -> score NULL")
        ck.check(one(cur, "SELECT student_qualifies(%s, %s)", (LEO, TEST_PROJECT + 1)) is False,
                 "no requirement -> does not qualify")
        nxt = one(cur, "SELECT next_notif_no(%s)", (LEO,))
        mx = one(cur, "SELECT MAX(notif_no) FROM notification WHERE student_id = %s", (LEO,))
        ck.check(nxt == (mx or 0) + 1, "next_notif_no = MAX + 1", (nxt, mx))
        ck.check(one(cur, "SELECT next_notif_no(-1)") == 1, "next_notif_no of a student "
                                                            "without notifications = 1")


def test_requirement_trigger_deferred():
    ck.section("trg_requirement_match (deferred) + notify_matching_students")
    with Tx() as cur:
        make_project(cur)
        ck.check(match_count(cur) == 0, "no match notification before COMMIT / SET CONSTRAINTS")
        cur.execute("SET CONSTRAINTS trg_requirement_match IMMEDIATE")
        expected = qualifying_set(cur)
        notified = notified_set(cur)
        ck.check(len(expected) > 0, "some students qualify", len(expected))
        ck.check(set(notified) == expected, "notified students = qualifying students",
                 (len(notified), len(expected)))
        ck.check(len(notified) == len(set(notified)), "one notification per student")
        ck.check(CREATOR not in notified, "creator not notified")
        ck.check(LEO in notified, "Leo notified")
        ck.check(one(cur, "SELECT notify_matching_students(%s)", (TEST_PROJECT,)) == 0,
                 "second call inserts 0 rows")
        rows = view_text(cur, LEO, TEST_PROJECT, "match")
        ck.check(rows and rows[0]["content"] ==
                 "Open project TEST BE1 Project matches your skill profile.",
                 "view text of the match notification", rows)
        ck.check(rows and rows[0]["is_read"] == 0, "match notification unread")
        cur.execute("SELECT COUNT(*) AS n FROM notification WHERE related_project_id = %s "
                    "AND (content IS NOT NULL OR created_at <> CURRENT_DATE OR is_read <> 0)",
                    (TEST_PROJECT,))
        ck.check(cur.fetchone()["n"] == 0, "content NULL, created today, unread")


def test_requirement_trigger_exclusions():
    ck.section("exclusions: members, applicants, already notified, closed projects")
    with Tx() as cur:
        make_project(cur)
        # an applicant and a member before the trigger fires
        cur.execute("SELECT s.student_id FROM student AS s "
                    "WHERE s.student_id NOT IN (%s, %s) AND student_qualifies(s.student_id, %s) "
                    "ORDER BY s.student_id LIMIT 3", (CREATOR, LEO, TEST_PROJECT))
        a, m, old = [r["student_id"] for r in cur.fetchall()]
        cur.execute("INSERT INTO application VALUES (%s, %s, 'pending', CURRENT_DATE)",
                    (a, TEST_PROJECT))
        cur.execute("INSERT INTO membership VALUES (%s, %s, 1, 'Developer', CURRENT_DATE)",
                    (TEST_PROJECT, m))
        cur.execute("INSERT INTO notification VALUES (%s, next_notif_no(%s), 'match', NULL, 1, "
                    "CURRENT_DATE - 3, %s)", (old, old, TEST_PROJECT))
        cur.execute("SET CONSTRAINTS trg_requirement_match IMMEDIATE")
        notified = notified_set(cur)
        ck.check(a not in notified, "current applicant not notified")
        ck.check(m not in notified, "current member not notified")
        ck.check(notified.count(old) == 1, "already notified student not notified twice")
        ck.check(set(notified) == qualifying_set(cur) - {a, m},
                 "everybody else who qualifies is notified")

    with Tx() as cur:
        make_project(cur, status="in_progress")
        cur.execute("SET CONSTRAINTS trg_requirement_match IMMEDIATE")
        ck.check(match_count(cur) == 0, "project not open -> no notification")
    with Tx() as cur:
        make_project(cur, deadline_days=-1)
        cur.execute("SET CONSTRAINTS trg_requirement_match IMMEDIATE")
        ck.check(match_count(cur) == 0, "deadline passed -> no notification")


def test_requirement_change():
    ck.section("edit flow: new requirements notify only newly matching students")
    with Tx() as cur:
        make_project(cur, requirements=((4, 3, 1), (13, 2, 1)))
        cur.execute("SET CONSTRAINTS trg_requirement_match IMMEDIATE")
        first = set(notified_set(cur))
        # make the project easier: only Web Development >= 3 mandatory
        cur.execute("DELETE FROM project_requirement WHERE project_id = %s", (TEST_PROJECT,))
        cur.execute("INSERT INTO project_requirement VALUES (%s, 4, 3, 1)", (TEST_PROJECT,))
        cur.execute("UPDATE project SET title = title WHERE project_id = %s", (TEST_PROJECT,))
        notified = notified_set(cur)
        ck.check(len(notified) == len(set(notified)), "still one notification per student")
        ck.check(set(notified) == first | qualifying_set(cur),
                 "old + newly qualifying students notified")
        ck.check(len(set(notified)) > len(first), "more students after relaxing",
                 (len(first), len(notified)))
        # UPDATE of a requirement fires the trigger too
        cur.execute("UPDATE project_requirement SET min_proficiency = 2 "
                    "WHERE project_id = %s AND skill_id = 4", (TEST_PROJECT,))
        ck.check(set(notified_set(cur)) == set(notified) | qualifying_set(cur),
                 "UPDATE of a requirement notifies newly qualifying students")


def test_project_reopened():
    ck.section("trg_project_reopened")
    with Tx() as cur:
        make_project(cur, status="completed")
        cur.execute("SET CONSTRAINTS trg_requirement_match IMMEDIATE")
        ck.check(match_count(cur) == 0, "completed project: nobody notified")
        cur.execute("UPDATE project SET status = 'in_progress' WHERE project_id = %s",
                    (TEST_PROJECT,))
        ck.check(match_count(cur) == 0, "in_progress: nobody notified")
        cur.execute("UPDATE project SET status = 'open' WHERE project_id = %s", (TEST_PROJECT,))
        ck.check(set(notified_set(cur)) == qualifying_set(cur),
                 "re-opened: qualifying students notified")
        n = match_count(cur)
        cur.execute("UPDATE project SET status = 'open', title = 'TEST BE1 Again' "
                    "WHERE project_id = %s", (TEST_PROJECT,))
        ck.check(match_count(cur) == n, "open -> open does not fire again")


def test_student_skill_trigger():
    ck.section("trg_student_skill_match + notify_student_matches")
    with Tx() as cur:
        make_project(cur, requirements=((38, 4, 1),))   # Excel >= 4, mandatory
        cur.execute("SET CONSTRAINTS trg_requirement_match IMMEDIATE")
        # a student without Excel
        cur.execute("SELECT s.student_id FROM student AS s "
                    "WHERE s.student_id <> %s AND NOT EXISTS (SELECT 1 FROM student_skill AS ss "
                    "  WHERE ss.student_id = s.student_id AND ss.skill_id = 38) "
                    "ORDER BY s.student_id LIMIT 1", (CREATOR,))
        sid = cur.fetchone()["student_id"]
        before = one(cur, "SELECT COUNT(*) FROM notification WHERE student_id = %s "
                          "AND type = 'match'", (sid,))
        cur.execute("INSERT INTO student_skill VALUES (%s, 38, 3)", (sid,))
        ck.check(sid not in notified_set(cur), "level 3 < 4: not notified")
        cur.execute("UPDATE student_skill SET proficiency = 4 WHERE student_id = %s "
                    "AND skill_id = 38", (sid,))
        ck.check(notified_set(cur).count(sid) == 1, "raised to 4: notified once")
        after_raise = one(cur, "SELECT COUNT(*) FROM notification WHERE student_id = %s "
                               "AND type = 'match'", (sid,))
        # every new notification is for an open project the student qualifies for
        cur.execute("SELECT n.related_project_id, student_qualifies(%s, n.related_project_id) AS q, "
                    "       p.status, p.deadline >= CURRENT_DATE AS future "
                    "FROM notification AS n JOIN project AS p ON p.project_id = n.related_project_id "
                    "WHERE n.student_id = %s AND n.type = 'match' "
                    "ORDER BY n.notif_no DESC LIMIT %s", (sid, sid, after_raise - before))
        new_rows = cur.fetchall()
        ck.check(all(r["q"] and r["status"] == "open" and r["future"] for r in new_rows),
                 "new notifications only for open projects the student qualifies for")
        cur.execute("SELECT COUNT(*) AS n, COUNT(DISTINCT notif_no) AS d FROM notification "
                    "WHERE student_id = %s", (sid,))
        r = cur.fetchone()
        ck.check(r["n"] == r["d"], "notif_no values are distinct")
        cur.execute("UPDATE student_skill SET proficiency = 1 WHERE student_id = %s "
                    "AND skill_id = 38", (sid,))
        cur.execute("UPDATE student_skill SET proficiency = 4 WHERE student_id = %s "
                    "AND skill_id = 38", (sid,))
        ck.check(notified_set(cur).count(sid) == 1, "lower then raise again: still one")
        ck.check(one(cur, "SELECT notify_student_matches(%s)", (sid,)) == 0,
                 "second call inserts 0 rows")

    with Tx() as cur:
        # a brand-new student who gets several matches at once (base + ROW_NUMBER)
        cur.execute("INSERT INTO student VALUES (990001, 'Test', 'Multi', "
                    "'test.be1.multi@aui.ma', DATE '2004-01-01')")
        cur.execute("INSERT INTO student_skill VALUES (990001, 4, 5), (990001, 13, 5), "
                    "(990001, 3, 5)")
        n = one(cur, "SELECT COUNT(*) FROM notification WHERE student_id = 990001")
        q = one(cur, "SELECT COUNT(*) FROM project AS p WHERE p.status = 'open' "
                     "AND p.deadline >= CURRENT_DATE AND student_qualifies(990001, p.project_id)")
        ck.check(n == q and n > 1, "new student notified for every qualifying open project",
                 (n, q))
        nos = one(cur, "SELECT array_agg(notif_no ORDER BY notif_no) FROM notification "
                       "WHERE student_id = 990001")
        ck.check(nos == list(range(1, n + 1)), "notif_no numbered 1..n", nos)


def test_application_triggers():
    ck.section("application guard / created / status / withdrawn")
    with Tx() as cur:
        make_project(cur)
        msg = raises(cur, "INSERT INTO application VALUES (%s, %s, 'pending', CURRENT_DATE)",
                     (CREATOR, TEST_PROJECT), "You cannot apply to your own project.")
        ck.check(msg is True, "guard: creator", msg)
        cur.execute("INSERT INTO membership VALUES (%s, 5, 1, 'Developer', CURRENT_DATE)",
                    (TEST_PROJECT,))
        msg = raises(cur, "INSERT INTO application VALUES (5, %s, 'pending', CURRENT_DATE)",
                     (TEST_PROJECT,), "You are already a member of this project.")
        ck.check(msg is True, "guard: member", msg)

        # apply
        before_creator = one(cur, "SELECT COUNT(*) FROM notification WHERE student_id = %s",
                             (CREATOR,))
        cur.execute("INSERT INTO application VALUES (%s, %s, 'pending', CURRENT_DATE)",
                    (LEO, TEST_PROJECT))
        rows = view_text(cur, LEO, TEST_PROJECT, "application")
        ck.check(len(rows) == 1 and rows[0]["content"] ==
                 "Your application to TEST BE1 Project is under review.",
                 "applicant notification (under review)", rows)
        cur.execute("SELECT content, related_project_id, is_read FROM notification "
                    "WHERE student_id = %s ORDER BY notif_no DESC LIMIT 1", (CREATOR,))
        sysrow = cur.fetchone()
        ck.check(sysrow["content"] == 'New application from Leo Silva to "TEST BE1 Project".',
                 "creator system notification text", sysrow)
        ck.check(sysrow["related_project_id"] is None and sysrow["is_read"] == 0,
                 "system notification: no project, unread")
        ck.check(one(cur, "SELECT COUNT(*) FROM notification WHERE student_id = %s",
                     (CREATOR,)) == before_creator + 1, "exactly one notification to creator")

        # status changes keep a single application notification
        cur.execute("UPDATE notification SET is_read = 1 WHERE student_id = %s "
                    "AND related_project_id = %s", (LEO, TEST_PROJECT))
        cur.execute("UPDATE application SET status = 'accepted' WHERE student_id = %s "
                    "AND project_id = %s", (LEO, TEST_PROJECT))
        rows = view_text(cur, LEO, TEST_PROJECT, "application")
        ck.check(len(rows) == 1 and rows[0]["content"] ==
                 "Your application to TEST BE1 Project was accepted." and rows[0]["is_read"] == 0,
                 "accepted: same notification, unread again", rows)
        cur.execute("UPDATE application SET status = 'accepted' WHERE student_id = %s "
                    "AND project_id = %s", (LEO, TEST_PROJECT))
        cur.execute("UPDATE application SET status = 'rejected' WHERE student_id = %s "
                    "AND project_id = %s", (LEO, TEST_PROJECT))
        rows = view_text(cur, LEO, TEST_PROJECT, "application")
        ck.check(len(rows) == 1 and rows[0]["content"].endswith("was rejected."),
                 "rejected: still one notification", rows)

        # withdraw (delete) removes the applicant's notification, not the creator's
        cur.execute("DELETE FROM application WHERE student_id = %s AND project_id = %s",
                    (LEO, TEST_PROJECT))
        ck.check(view_text(cur, LEO, TEST_PROJECT, "application") == [],
                 "withdrawn: application notification deleted")
        ck.check(one(cur, "SELECT COUNT(*) FROM notification WHERE student_id = %s",
                     (CREATOR,)) == before_creator + 1, "creator's system notification stays")
        # applying again creates a fresh single notification
        cur.execute("INSERT INTO application VALUES (%s, %s, 'pending', CURRENT_DATE)",
                    (LEO, TEST_PROJECT))
        ck.check(len(view_text(cur, LEO, TEST_PROJECT, "application")) == 1,
                 "re-apply: one application notification")

        # an application whose notification is missing gets one on status change
        cur.execute("DELETE FROM notification WHERE student_id = %s AND type = 'application' "
                    "AND related_project_id = %s", (LEO, TEST_PROJECT))
        cur.execute("UPDATE application SET status = 'accepted' WHERE student_id = %s "
                    "AND project_id = %s", (LEO, TEST_PROJECT))
        ck.check(len(view_text(cur, LEO, TEST_PROJECT, "application")) == 1,
                 "status change inserts a missing notification")

    with Tx() as cur:
        make_project(cur, status="in_progress")
        msg = raises(cur, "INSERT INTO application VALUES (%s, %s, 'pending', CURRENT_DATE)",
                     (LEO, TEST_PROJECT), "This project is not open for applications.")
        ck.check(msg is True, "guard: not open", msg)
    with Tx() as cur:
        make_project(cur, deadline_days=-2)
        msg = raises(cur, "INSERT INTO application VALUES (%s, %s, 'pending', CURRENT_DATE)",
                     (LEO, TEST_PROJECT), "The application deadline has passed.")
        ck.check(msg is True, "guard: deadline passed", msg)
    with Tx() as cur:
        cur.execute("SAVEPOINT sp")
        try:
            cur.execute("INSERT INTO application VALUES (%s, 987654, 'pending', CURRENT_DATE)",
                        (LEO,))
            ok = False
        except psycopg.errors.ForeignKeyViolation:
            ok = True
        ck.check(ok, "unknown project: foreign key error (guard lets it through)")


def test_membership_triggers():
    ck.section("membership created / removed")
    with Tx() as cur:
        make_project(cur)
        ck.check(view_text(cur, CREATOR, TEST_PROJECT, "team") == [],
                 "no team notification for the creator")
        cur.execute("INSERT INTO team VALUES (%s, 2, 'Design Squad')", (TEST_PROJECT,))
        cur.execute("INSERT INTO membership VALUES (%s, %s, 2, 'Designer', CURRENT_DATE)",
                    (TEST_PROJECT, LEO))
        rows = view_text(cur, LEO, TEST_PROJECT, "team")
        ck.check(len(rows) == 1 and rows[0]["content"] == "You joined team Design Squad.",
                 "team notification text", rows)
        cur.execute("DELETE FROM membership WHERE project_id = %s AND student_id = %s",
                    (TEST_PROJECT, LEO))
        ck.check(view_text(cur, LEO, TEST_PROJECT, "team") == [],
                 "removed member: team notification deleted")
        cur.execute("INSERT INTO membership VALUES (%s, %s, 1, 'Developer', CURRENT_DATE)",
                    (TEST_PROJECT, LEO))
        rows = view_text(cur, LEO, TEST_PROJECT, "team")
        ck.check(len(rows) == 1 and rows[0]["content"] == "You joined team Core.",
                 "re-joined: one team notification")


def test_endorsement_trigger():
    ck.section("trg_endorsement_created")
    with Tx() as cur:
        cur.execute("SELECT ss.skill_id, sk.skill_name FROM student_skill AS ss "
                    "JOIN skill AS sk ON sk.skill_id = ss.skill_id "
                    "WHERE ss.student_id = %s AND NOT EXISTS (SELECT 1 FROM endorsement AS e "
                    "  WHERE e.faculty_id = 1 AND e.student_id = ss.student_id "
                    "    AND e.skill_id = ss.skill_id) ORDER BY ss.skill_id LIMIT 1", (LEO,))
        skill = cur.fetchone()
        cur.execute("INSERT INTO endorsement VALUES (1, %s, %s, CURRENT_DATE)",
                    (LEO, skill["skill_id"]))
        cur.execute("SELECT type, content, related_project_id, is_read, created_at = CURRENT_DATE "
                    "AS today FROM notification WHERE student_id = %s ORDER BY notif_no DESC "
                    "LIMIT 1", (LEO,))
        row = cur.fetchone()
        ck.check(row["type"] == "system" and row["content"] ==
                 f"Dr. Amara Okafor endorsed your {skill['skill_name']} skill.",
                 "endorsement notification text", row)
        ck.check(row["related_project_id"] is None and row["is_read"] == 0 and row["today"],
                 "endorsement notification: no project, unread, today")


def test_deferred_trigger_fires_at_commit():
    ck.section("deferred trigger really fires at COMMIT (committed TEST project, then deleted)")
    project_id = None
    try:
        with psycopg.connect(INFO, row_factory=dict_row) as conn:
            cur = conn.cursor()
            project_id = one(cur, "SELECT COALESCE(MAX(project_id), 0) + 1 FROM project")
            make_project(cur, project_id=project_id, title="TEST BE1 Commit")
            ck.check(match_count(cur, project_id) == 0, "nothing before COMMIT")
            conn.commit()
            n = match_count(cur, project_id)
            expected = qualifying_set(cur, project_id)
            ck.check(n == len(expected) and n > 0, "after COMMIT: qualifying students notified",
                     (n, len(expected)))
            conn.commit()
    finally:
        if project_id is not None:
            dev_sql("DELETE FROM project WHERE project_id = %s AND title = 'TEST BE1 Commit'",
                    (project_id,))
    left = dev_sql("SELECT COUNT(*) AS n FROM notification WHERE related_project_id = %s",
                   (project_id,))[0]["n"]
    ck.check(left == 0, "cleanup: notifications removed with the project (cascade)")


def test_idempotent_script_markers():
    ck.section("SQL file is written to be re-runnable")
    path = os.path.join(os.path.dirname(__file__), "..", "database",
                        "team_11_triggers_and_functions.sql")
    text = open(path, encoding="utf-8").read()
    creates = text.count("\nCREATE TRIGGER") + text.count("\nCREATE CONSTRAINT TRIGGER")
    ck.check(creates == len(TRIGGERS), "one CREATE per trigger", creates)
    ck.check(text.count("\nDROP TRIGGER IF EXISTS") == len(TRIGGERS),
             "DROP TRIGGER IF EXISTS before each trigger")
    ck.check("CREATE FUNCTION" not in text, "functions use CREATE OR REPLACE")
    ck.check(text.count("\nCREATE INDEX IF NOT EXISTS") == len(INDEXES),
             "CREATE INDEX IF NOT EXISTS for each index")
    ck.check("DROP DATABASE" not in text and "\\c " not in text, "no DROP DATABASE / \\c")


def main():
    cleanup_test_rows()
    for test in (test_objects_installed, test_functions, test_requirement_trigger_deferred,
                 test_requirement_trigger_exclusions, test_requirement_change,
                 test_project_reopened, test_student_skill_trigger, test_application_triggers,
                 test_membership_triggers, test_endorsement_trigger,
                 test_deferred_trigger_fires_at_commit, test_idempotent_script_markers):
        ck.run(test)
    cleanup_test_rows()
    return ck.summary()


if __name__ == "__main__":
    sys.exit(main())
