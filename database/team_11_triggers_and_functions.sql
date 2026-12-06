/***********************************************************************************************
 * CSC 3326                                 Database Systems                         Fall 2026 *
 *                                                                                             *
 * PostgreSQL functions, triggers and indexes of the GoStartup prototype.                      *
 * Core feature: trigger-based matching notifications. When a project is published             *
 * (or re-opened), the database notifies every student whose skill profile satisfies           *
 * the project's requirements; when a student adds or raises a skill, the database             *
 * notifies that student about the open projects they now qualify for.                         *
 * Other triggers keep the notifications in line with applications, team memberships           *
 * and faculty endorsements, and guard the insertion of applications.                          *
 * Real-time updates: every table announces its changes on the LISTEN/NOTIFY channel           *
 * 'gostartup_changes', so open GoStartup pages refresh by themselves (section 5).              *
 *                                                                                             *
 * The script is idempotent (CREATE OR REPLACE, DROP TRIGGER IF EXISTS,                        *
 * CREATE INDEX IF NOT EXISTS) and changes no data, so it can be re-run safely.                *
 *                                                                                             *
 * Team 11, last updated: Dec 6, 2026                                                          *
 * Usage: psql -d gostartup -v ON_ERROR_STOP=1 -f team_11_triggers_and_functions.sql -U <user> *
 **********************************************************************************************/

-- Everything is created in one transaction: either all objects are (re)created or none.
BEGIN;

-- Hide the "already exists, skipping" notices when the script is re-run.
SET LOCAL client_min_messages TO warning;


-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
-- 1. Matching functions
-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --

-- A requirement (project_id, skill_id, min_proficiency, is_mandatory) is MET by a
-- student when student_skill.proficiency >= min_proficiency for that skill.
-- A student QUALIFIES for a project when every mandatory requirement is met and at
-- least one requirement (mandatory or optional) is met.


-- next_notif_no(student): next free notification number of a student.
-- notification has the composite key (student_id, notif_no) and no sequence.
-- Note: it cannot see rows inserted earlier by the same statement, so an
-- INSERT ... SELECT that creates several rows for ONE student must number them
-- itself (see notify_student_matches).

CREATE OR REPLACE FUNCTION next_notif_no(p_student int)
RETURNS int
LANGUAGE sql
AS $$
  SELECT COALESCE(MAX(n.notif_no), 0) + 1
  FROM notification AS n
  WHERE n.student_id = p_student;
$$;


-- project_match_score(student, project): percentage (0-100) of the project's
-- requirements met by the student; NULL when the project has no requirement.
-- STRICT: a NULL student (visitor, faculty) gives NULL without running the query.

CREATE OR REPLACE FUNCTION project_match_score(p_student int, p_project int)
RETURNS numeric
LANGUAGE sql STABLE STRICT
AS $$
  SELECT CASE WHEN COUNT(*) = 0 THEN NULL
              ELSE ROUND(100.0 * COUNT(ss.skill_id) / COUNT(*), 0)
         END
  FROM project_requirement AS pr
  LEFT OUTER JOIN student_skill AS ss ON ss.student_id = p_student
                                     AND ss.skill_id = pr.skill_id
                                     AND ss.proficiency >= pr.min_proficiency
  WHERE pr.project_id = p_project;
$$;


-- student_qualifies(student, project): all mandatory requirements met AND at least
-- one requirement met. FALSE for a project without requirements, NULL for a NULL
-- student (STRICT).

CREATE OR REPLACE FUNCTION student_qualifies(p_student int, p_project int)
RETURNS boolean
LANGUAGE sql STABLE STRICT
AS $$
  SELECT COUNT(ss.skill_id) >= 1
     AND COUNT(*) FILTER (WHERE pr.is_mandatory = 1 AND ss.skill_id IS NULL) = 0
  FROM project_requirement AS pr
  LEFT OUTER JOIN student_skill AS ss ON ss.student_id = p_student
                                     AND ss.skill_id = pr.skill_id
                                     AND ss.proficiency >= pr.min_proficiency
  WHERE pr.project_id = p_project;
$$;


-- notify_matching_students(project): project side of the matching.
-- If the project is open and its deadline is not passed, insert one 'match'
-- notification for every qualifying student, except the creator, the current
-- members, the current applicants and the students already notified about this
-- project. Returns the number of notifications inserted (0 on a second call).
-- Each student appears at most once in the SELECT, so next_notif_no() can be
-- called per row.

CREATE OR REPLACE FUNCTION notify_matching_students(p_project int)
RETURNS int
LANGUAGE plpgsql
AS $$
DECLARE
  v_inserted int;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM project AS p
                 WHERE p.project_id = p_project
                   AND p.status = 'open'
                   AND p.deadline >= CURRENT_DATE) THEN
    RETURN 0;
  END IF;

  INSERT INTO notification (student_id, notif_no, type, content, is_read, created_at, related_project_id)
  SELECT q.student_id, next_notif_no(q.student_id), 'match', NULL, 0, CURRENT_DATE, p_project
  FROM (SELECT ss.student_id
        FROM project_requirement AS pr
        JOIN student_skill AS ss ON ss.skill_id = pr.skill_id
                                AND ss.proficiency >= pr.min_proficiency
        WHERE pr.project_id = p_project
        GROUP BY ss.student_id
        -- at least one requirement is met (the join), and all mandatory ones are
        HAVING COUNT(*) FILTER (WHERE pr.is_mandatory = 1) =
               (SELECT COUNT(*) FROM project_requirement AS r
                WHERE r.project_id = p_project AND r.is_mandatory = 1)) AS q
  WHERE q.student_id <> (SELECT p.creator_id FROM project AS p WHERE p.project_id = p_project)
    AND NOT EXISTS (SELECT 1 FROM membership AS m
                    WHERE m.project_id = p_project AND m.student_id = q.student_id)
    AND NOT EXISTS (SELECT 1 FROM application AS a
                    WHERE a.project_id = p_project AND a.student_id = q.student_id)
    AND NOT EXISTS (SELECT 1 FROM notification AS n
                    WHERE n.student_id = q.student_id
                      AND n.type = 'match'
                      AND n.related_project_id = p_project);

  GET DIAGNOSTICS v_inserted = ROW_COUNT;
  RETURN v_inserted;
END;
$$;


-- notify_student_matches(student): student side of the matching.
-- Insert one 'match' notification for the student for every open project
-- (deadline not passed) they qualify for, with the same exclusions as above.
-- Returns the number of notifications inserted.

CREATE OR REPLACE FUNCTION notify_student_matches(p_student int)
RETURNS int
LANGUAGE plpgsql
AS $$
DECLARE
  v_base     int;
  v_inserted int;
BEGIN
  -- Several rows for the SAME student: compute the first free notif_no once and
  -- number the rows, because next_notif_no() cannot see rows inserted by the
  -- same INSERT statement.
  v_base := next_notif_no(p_student);

  INSERT INTO notification (student_id, notif_no, type, content, is_read, created_at, related_project_id)
  SELECT p_student, v_base + ROW_NUMBER() OVER (ORDER BY q.project_id) - 1,
         'match', NULL, 0, CURRENT_DATE, q.project_id
  FROM (SELECT p.project_id
        FROM project AS p
        WHERE p.status = 'open'
          AND p.deadline >= CURRENT_DATE
          AND p.creator_id <> p_student
          AND student_qualifies(p_student, p.project_id)
          AND NOT EXISTS (SELECT 1 FROM membership AS m
                          WHERE m.project_id = p.project_id AND m.student_id = p_student)
          AND NOT EXISTS (SELECT 1 FROM application AS a
                          WHERE a.project_id = p.project_id AND a.student_id = p_student)
          AND NOT EXISTS (SELECT 1 FROM notification AS n
                          WHERE n.student_id = p_student
                            AND n.type = 'match'
                            AND n.related_project_id = p.project_id)) AS q;

  GET DIAGNOSTICS v_inserted = ROW_COUNT;
  RETURN v_inserted;
END;
$$;


-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
-- 2. Trigger functions
-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --

-- Notification rules (CHECK constraints chk_notif_content and chk_notif_project):
--   'match', 'application', 'team': content NULL, related_project_id set
--     (the notification_message view builds the text);
--   'system': content set, related_project_id NULL.
-- Every notification is created unread (is_read = 0) with today's date.


-- project_requirement: a requirement was inserted or changed -> notify the
-- matching students. The trigger is DEFERRED to COMMIT, so a new project is
-- evaluated once all its requirements and the creator's membership exist.
-- It fires once per requirement row; the de-duplication inside
-- notify_matching_students makes the repeated calls harmless.

CREATE OR REPLACE FUNCTION trg_fn_requirement_match()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  PERFORM notify_matching_students(NEW.project_id);
  RETURN NULL;
END;
$$;


-- project: the status changed back to 'open' -> notify the matching students.

CREATE OR REPLACE FUNCTION trg_fn_project_reopened()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  PERFORM notify_matching_students(NEW.project_id);
  RETURN NULL;
END;
$$;


-- student_skill: a skill was added, or its level was raised -> notify the student
-- about the open projects they now qualify for. Lowering a level never creates
-- notifications. (A WHEN clause cannot use OLD in an INSERT trigger, so the test
-- is done here.)

CREATE OR REPLACE FUNCTION trg_fn_student_skill_match()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.proficiency <= OLD.proficiency THEN
      RETURN NULL;
    END IF;
  END IF;

  PERFORM notify_student_matches(NEW.student_id);
  RETURN NULL;
END;
$$;


-- application (BEFORE INSERT): business rules that involve other tables.
-- A rejected application raises check_violation with a readable message; the
-- Flask app shows that message to the user.

CREATE OR REPLACE FUNCTION trg_fn_application_guard()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
  v_project project%ROWTYPE;
BEGIN
  SELECT * INTO v_project
  FROM project AS p
  WHERE p.project_id = NEW.project_id;

  IF NOT FOUND THEN
    -- unknown project: the foreign key 'receives' reports the error
    RETURN NEW;
  END IF;

  IF v_project.status <> 'open' THEN
    RAISE EXCEPTION USING ERRCODE = 'check_violation',
          MESSAGE = 'This project is not open for applications.';
  END IF;

  IF v_project.deadline < CURRENT_DATE THEN
    RAISE EXCEPTION USING ERRCODE = 'check_violation',
          MESSAGE = 'The application deadline has passed.';
  END IF;

  IF NEW.student_id = v_project.creator_id THEN
    RAISE EXCEPTION USING ERRCODE = 'check_violation',
          MESSAGE = 'You cannot apply to your own project.';
  END IF;

  IF EXISTS (SELECT 1 FROM membership AS m
             WHERE m.project_id = NEW.project_id AND m.student_id = NEW.student_id) THEN
    RAISE EXCEPTION USING ERRCODE = 'check_violation',
          MESSAGE = 'You are already a member of this project.';
  END IF;

  RETURN NEW;
END;
$$;


-- application (AFTER INSERT): (1) 'application' notification to the applicant
-- ("Your application to X is under review." in the view); (2) 'system'
-- notification to the project's creator. At most one 'application' notification
-- is kept per (student, project): an old one is refreshed instead of duplicated.

CREATE OR REPLACE FUNCTION trg_fn_application_created()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
  v_creator   int;
  v_title     varchar(100);
  v_applicant varchar(61);
BEGIN
  UPDATE notification
  SET is_read = 0, created_at = CURRENT_DATE
  WHERE student_id = NEW.student_id
    AND type = 'application'
    AND related_project_id = NEW.project_id;

  IF NOT FOUND THEN
    INSERT INTO notification (student_id, notif_no, type, content, is_read, created_at, related_project_id)
    VALUES (NEW.student_id, next_notif_no(NEW.student_id), 'application', NULL, 0, CURRENT_DATE,
            NEW.project_id);
  END IF;

  SELECT p.creator_id, p.title INTO v_creator, v_title
  FROM project AS p
  WHERE p.project_id = NEW.project_id;

  SELECT s.first_name || ' ' || s.last_name INTO v_applicant
  FROM student AS s
  WHERE s.student_id = NEW.student_id;

  IF v_creator IS NOT NULL AND v_creator <> NEW.student_id THEN
    INSERT INTO notification (student_id, notif_no, type, content, is_read, created_at, related_project_id)
    VALUES (v_creator, next_notif_no(v_creator), 'system',
            'New application from ' || v_applicant || ' to "' || v_title || '".',
            0, CURRENT_DATE, NULL);
  END IF;

  RETURN NULL;
END;
$$;


-- application (AFTER UPDATE OF status): the applicant's 'application'
-- notification is marked unread again with today's date; the view text follows
-- the new status ("... was accepted." / "... was rejected."). If the student has
-- no such notification yet, one is inserted.

CREATE OR REPLACE FUNCTION trg_fn_application_status()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  UPDATE notification
  SET is_read = 0, created_at = CURRENT_DATE
  WHERE student_id = NEW.student_id
    AND type = 'application'
    AND related_project_id = NEW.project_id;

  IF NOT FOUND THEN
    INSERT INTO notification (student_id, notif_no, type, content, is_read, created_at, related_project_id)
    VALUES (NEW.student_id, next_notif_no(NEW.student_id), 'application', NULL, 0, CURRENT_DATE,
            NEW.project_id);
  END IF;

  RETURN NULL;
END;
$$;


-- application (AFTER DELETE): a withdrawn application must not keep saying
-- "under review": delete the applicant's 'application' notifications for that
-- project. (The creator's 'system' notification stays.)

CREATE OR REPLACE FUNCTION trg_fn_application_withdrawn()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  DELETE FROM notification
  WHERE student_id = OLD.student_id
    AND type = 'application'
    AND related_project_id = OLD.project_id;

  RETURN NULL;
END;
$$;


-- membership (AFTER INSERT): 'team' notification ("You joined team X." in the
-- view), except for the project's creator, who joins team 1 when the project is
-- created. At most one 'team' notification per (student, project).

CREATE OR REPLACE FUNCTION trg_fn_membership_created()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM project AS p
             WHERE p.project_id = NEW.project_id AND p.creator_id = NEW.student_id) THEN
    RETURN NULL;
  END IF;

  UPDATE notification
  SET is_read = 0, created_at = CURRENT_DATE
  WHERE student_id = NEW.student_id
    AND type = 'team'
    AND related_project_id = NEW.project_id;

  IF NOT FOUND THEN
    INSERT INTO notification (student_id, notif_no, type, content, is_read, created_at, related_project_id)
    VALUES (NEW.student_id, next_notif_no(NEW.student_id), 'team', NULL, 0, CURRENT_DATE,
            NEW.project_id);
  END IF;

  RETURN NULL;
END;
$$;


-- membership (AFTER DELETE): the student left the project, so the view could no
-- longer find the team name: delete the student's 'team' notifications for it.

CREATE OR REPLACE FUNCTION trg_fn_membership_removed()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  DELETE FROM notification
  WHERE student_id = OLD.student_id
    AND type = 'team'
    AND related_project_id = OLD.project_id;

  RETURN NULL;
END;
$$;


-- endorsement (AFTER INSERT): 'system' notification to the endorsed student,
-- e.g. "Dr. Amara Okafor endorsed your SQL Databases skill."

CREATE OR REPLACE FUNCTION trg_fn_endorsement_created()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
  v_faculty_name varchar(60);
  v_skill_name   varchar(50);
BEGIN
  SELECT f.faculty_name INTO v_faculty_name
  FROM faculty AS f
  WHERE f.faculty_id = NEW.faculty_id;

  SELECT sk.skill_name INTO v_skill_name
  FROM skill AS sk
  WHERE sk.skill_id = NEW.skill_id;

  INSERT INTO notification (student_id, notif_no, type, content, is_read, created_at, related_project_id)
  VALUES (NEW.student_id, next_notif_no(NEW.student_id), 'system',
          v_faculty_name || ' endorsed your ' || v_skill_name || ' skill.',
          0, CURRENT_DATE, NULL);

  RETURN NULL;
END;
$$;


-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
-- 3. Triggers
-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --

-- Project side of the matching (deferred to COMMIT).
DROP TRIGGER IF EXISTS trg_requirement_match ON project_requirement;
CREATE CONSTRAINT TRIGGER trg_requirement_match
AFTER INSERT OR UPDATE ON project_requirement
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
EXECUTE FUNCTION trg_fn_requirement_match();

-- A project that becomes open again is announced again (to newly matching students).
DROP TRIGGER IF EXISTS trg_project_reopened ON project;
CREATE TRIGGER trg_project_reopened
AFTER UPDATE OF status ON project
FOR EACH ROW
WHEN (NEW.status = 'open' AND OLD.status IS DISTINCT FROM 'open')
EXECUTE FUNCTION trg_fn_project_reopened();

-- Student side of the matching.
DROP TRIGGER IF EXISTS trg_student_skill_match ON student_skill;
CREATE TRIGGER trg_student_skill_match
AFTER INSERT OR UPDATE OF proficiency ON student_skill
FOR EACH ROW
EXECUTE FUNCTION trg_fn_student_skill_match();

-- Applications.
DROP TRIGGER IF EXISTS trg_application_guard ON application;
CREATE TRIGGER trg_application_guard
BEFORE INSERT ON application
FOR EACH ROW
EXECUTE FUNCTION trg_fn_application_guard();

DROP TRIGGER IF EXISTS trg_application_created ON application;
CREATE TRIGGER trg_application_created
AFTER INSERT ON application
FOR EACH ROW
EXECUTE FUNCTION trg_fn_application_created();

DROP TRIGGER IF EXISTS trg_application_status ON application;
CREATE TRIGGER trg_application_status
AFTER UPDATE OF status ON application
FOR EACH ROW
WHEN (OLD.status IS DISTINCT FROM NEW.status)
EXECUTE FUNCTION trg_fn_application_status();

DROP TRIGGER IF EXISTS trg_application_withdrawn ON application;
CREATE TRIGGER trg_application_withdrawn
AFTER DELETE ON application
FOR EACH ROW
EXECUTE FUNCTION trg_fn_application_withdrawn();

-- Teams.
DROP TRIGGER IF EXISTS trg_membership_created ON membership;
CREATE TRIGGER trg_membership_created
AFTER INSERT ON membership
FOR EACH ROW
EXECUTE FUNCTION trg_fn_membership_created();

DROP TRIGGER IF EXISTS trg_membership_removed ON membership;
CREATE TRIGGER trg_membership_removed
AFTER DELETE ON membership
FOR EACH ROW
EXECUTE FUNCTION trg_fn_membership_removed();

-- Endorsements.
DROP TRIGGER IF EXISTS trg_endorsement_created ON endorsement;
CREATE TRIGGER trg_endorsement_created
AFTER INSERT ON endorsement
FOR EACH ROW
EXECUTE FUNCTION trg_fn_endorsement_created();


-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
-- 4. Indexes (foreign-key and filter columns used by the matching and the pages)
-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --

-- matching: students holding a skill at a given level
CREATE INDEX IF NOT EXISTS idx_student_skill_skill_id_proficiency
  ON student_skill (skill_id, proficiency);
-- skill catalog, projects filtered by skill
CREATE INDEX IF NOT EXISTS idx_project_requirement_skill_id
  ON project_requirement (skill_id);
-- projects created by a student
CREATE INDEX IF NOT EXISTS idx_project_creator_id
  ON project (creator_id);
-- open projects whose deadline is not passed
CREATE INDEX IF NOT EXISTS idx_project_status_deadline
  ON project (status, deadline);
-- projects sponsored by a faculty member / organization
CREATE INDEX IF NOT EXISTS idx_project_sponsor_id
  ON project (sponsor_id);
-- applications of a project by status
CREATE INDEX IF NOT EXISTS idx_application_project_id_status
  ON application (project_id, status);
-- memberships of a student
CREATE INDEX IF NOT EXISTS idx_membership_student_id
  ON membership (student_id);
-- members of a team (foreign key to team)
CREATE INDEX IF NOT EXISTS idx_membership_project_id_team_no
  ON membership (project_id, team_no);
-- notification center and unread badge
CREATE INDEX IF NOT EXISTS idx_notification_student_id_is_read
  ON notification (student_id, is_read);
-- "already notified about this project" and notified counts per project
CREATE INDEX IF NOT EXISTS idx_notification_related_project_id_type
  ON notification (related_project_id, type);
-- endorsement counts per student skill
CREATE INDEX IF NOT EXISTS idx_endorsement_student_id_skill_id
  ON endorsement (student_id, skill_id);
-- skill hierarchy (WITH RECURSIVE on parent_skill_id)
CREATE INDEX IF NOT EXISTS idx_skill_parent_skill_id
  ON skill (parent_skill_id);


-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
-- 5. Real-time updates (LISTEN / NOTIFY)
-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --

-- Every change to a GoStartup table, whoever makes it (the app, psql, pgAdmin, a
-- teammate on a shared server), sends a message on the channel 'gostartup_changes':
--     {"table": "project", "op": "UPDATE"}
-- The Flask app LISTENs on that channel and streams the messages to the open pages
-- (Server-Sent Events on /api/events); a page that shows that table refreshes itself.
-- NOTIFY is transactional: messages are delivered only when the transaction COMMITs
-- (a ROLLBACK sends nothing), and identical messages of one transaction are merged.
-- The triggers are statement-level, so a statement that changes 1,000 rows still
-- sends one message.

CREATE OR REPLACE FUNCTION trg_fn_realtime_change()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  PERFORM pg_notify('gostartup_changes',
                    json_build_object('table', TG_TABLE_NAME, 'op', TG_OP)::text);
  RETURN NULL;
END;
$$;

-- One trigger per table: trg_realtime_<table>
DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['student', 'student_interest', 'skill', 'student_skill',
                           'sponsor', 'faculty', 'organization', 'project',
                           'student_project', 'startup_project', 'project_requirement',
                           'application', 'team', 'membership', 'notification',
                           'endorsement']
  LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS %I ON %I', 'trg_realtime_' || t, t);
    EXECUTE format('CREATE TRIGGER %I AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON %I '
                   'FOR EACH STATEMENT EXECUTE FUNCTION trg_fn_realtime_change()',
                   'trg_realtime_' || t, t);
  END LOOP;
END;
$$;


COMMIT;

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
