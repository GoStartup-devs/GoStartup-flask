/******************************************************************************************
 * CSC 3326                                 Database Systems                     Fall 2026 *
 *                                                                                        *
 * Demonstration of the GoStartup trigger-based matching notifications.                   *
 * Everything runs inside BEGIN ... ROLLBACK: the script changes nothing in the database. *
 * Requires team_11_triggers_and_functions.sql to be installed first.                     *
 *                                                                                        *
 * Team 11, last updated: Dec 5, 2026                                                     *
 * Usage: psql -d gostartup -v ON_ERROR_STOP=1 -f team_11_trigger_demo.sql -U <user>      *
 ******************************************************************************************/

\set QUIET 1
\pset null '(null)'
\pset footer off
\set QUIET 0

-- Numbers before the demo, to prove at the end that nothing was kept.
SELECT COUNT(*) AS notifications_before FROM notification \gset
SELECT COUNT(*) AS projects_before FROM project \gset

BEGIN;

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
\echo
\echo '=================================================================================='
\echo ' Step 1. A student skill profile and the matching rule'
\echo '=================================================================================='
\echo 'Leo Silva (student 168) and the skills he listed (proficiency 1 = Beginner ... 5 = Expert):'

SELECT s.student_id, s.first_name || ' ' || s.last_name AS student,
       sk.skill_name, ss.proficiency
FROM student AS s
JOIN student_skill AS ss ON ss.student_id = s.student_id
JOIN skill AS sk         ON sk.skill_id = ss.skill_id
WHERE s.student_id = 168
ORDER BY ss.proficiency DESC, sk.skill_name;

\echo 'Rule: a requirement is met when proficiency >= min_proficiency.'
\echo 'A student QUALIFIES for a project when every mandatory requirement is met and at'
\echo 'least one requirement is met: student_qualifies(student, project).'
\echo 'project_match_score(student, project) = percentage of requirements met.'

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
\echo
\echo '=================================================================================='
\echo ' Step 2. Student 821 publishes a new open project (one transaction)'
\echo '=================================================================================='

SELECT COALESCE(MAX(project_id), 0) + 1 AS demo_project FROM project \gset
-- also stored as a setting, for the DO blocks below (psql variables are not
-- replaced inside dollar-quoted strings)
SELECT set_config('demo.project', :'demo_project', true) AS demo_project_id;

INSERT INTO project (project_id, title, description, deadline, status, project_type, creator_id, sponsor_id)
VALUES (:demo_project, 'DEMO Campus Market App',
        'Web marketplace where AUI students buy and sell used textbooks.',
        CURRENT_DATE + 30, 'open', 'student', 821, NULL);

INSERT INTO student_project (project_id, course_name)
VALUES (:demo_project, 'CSC 3326 Database Systems');

INSERT INTO project_requirement (project_id, skill_id, min_proficiency, is_mandatory)
VALUES (:demo_project,  4, 3, 1),     -- Web Development    >= 3, mandatory
       (:demo_project, 13, 2, 1),     -- JavaScript         >= 2, mandatory
       (:demo_project, 40, 3, 0);     -- Product Management >= 3, optional

INSERT INTO team (project_id, team_no, team_name)
VALUES (:demo_project, 1, 'Campus Market Core Team');

INSERT INTO membership (project_id, student_id, team_no, role, joined_at)
VALUES (:demo_project, 821, 1, 'Project Lead', CURRENT_DATE);

SELECT p.project_id, p.title, p.status, p.deadline,
       sk.skill_name, pr.min_proficiency,
       CASE pr.is_mandatory WHEN 1 THEN 'mandatory' ELSE 'optional' END AS requirement
FROM project AS p
JOIN project_requirement AS pr ON pr.project_id = p.project_id
JOIN skill AS sk               ON sk.skill_id = pr.skill_id
WHERE p.project_id = :demo_project
ORDER BY pr.is_mandatory DESC, sk.skill_name;

\echo 'trg_requirement_match is DEFERRABLE INITIALLY DEFERRED: it waits for COMMIT,'
\echo 'so no match notification exists yet for the new project:'

SELECT COUNT(*) AS match_notifications_before_commit
FROM notification AS n
WHERE n.type = 'match' AND n.related_project_id = :demo_project;

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
\echo
\echo '=================================================================================='
\echo ' Step 3. Fire the deferred trigger now (as COMMIT would do)'
\echo '=================================================================================='
\echo 'SET CONSTRAINTS trg_requirement_match IMMEDIATE;'

SET CONSTRAINTS trg_requirement_match IMMEDIATE;

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
\echo
\echo '=================================================================================='
\echo ' Step 4. Match notifications created by PostgreSQL'
\echo '=================================================================================='

SELECT COUNT(*) AS match_notifications_created
FROM notification AS n
WHERE n.type = 'match' AND n.related_project_id = :demo_project;

\echo 'Same set as the students for whom student_qualifies() is true (creator excluded):'

SELECT (SELECT COUNT(*)
        FROM student AS s
        WHERE s.student_id <> 821
          AND student_qualifies(s.student_id, :demo_project)) AS qualifying_students,
       (SELECT COUNT(*)
        FROM (SELECT s.student_id
              FROM student AS s
              WHERE s.student_id <> 821
                AND student_qualifies(s.student_id, :demo_project)
              EXCEPT
              SELECT n.student_id
              FROM notification AS n
              WHERE n.type = 'match' AND n.related_project_id = :demo_project) AS d)
         AS qualifying_but_not_notified,
       (SELECT COUNT(*)
        FROM (SELECT n.student_id
              FROM notification AS n
              WHERE n.type = 'match' AND n.related_project_id = :demo_project
              EXCEPT
              SELECT s.student_id
              FROM student AS s
              WHERE student_qualifies(s.student_id, :demo_project)) AS d)
         AS notified_but_not_qualifying;

\echo 'A few of them, read through the notification_message view:'

SELECT nm.student_id, s.first_name || ' ' || s.last_name AS student,
       project_match_score(nm.student_id, :demo_project) AS match_score,
       nm.type, nm.content, nm.created_at
FROM notification_message AS nm
JOIN student AS s ON s.student_id = nm.student_id
WHERE nm.type = 'match' AND nm.related_project_id = :demo_project
ORDER BY match_score DESC, nm.student_id
LIMIT 5;

\echo 'Leo Silva (168) qualifies too:'

SELECT nm.student_id, nm.notif_no, nm.type, nm.content, nm.is_read
FROM notification_message AS nm
WHERE nm.student_id = 168 AND nm.related_project_id = :demo_project;

\echo 'Calling the function again inserts nothing (a student is notified once per project):'

SELECT notify_matching_students(:demo_project) AS inserted_by_second_call;

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
\echo
\echo '=================================================================================='
\echo ' Step 5. Leo Silva applies to the project'
\echo '=================================================================================='

INSERT INTO application (student_id, project_id, status, applied_on)
VALUES (168, :demo_project, 'pending', CURRENT_DATE);

\echo 'trg_application_created: notification to the applicant ...'

SELECT nm.student_id, nm.notif_no, nm.type, nm.content
FROM notification_message AS nm
WHERE nm.student_id = 168 AND nm.related_project_id = :demo_project
ORDER BY nm.notif_no;

\echo '... and a system notification to the project creator (student 821):'

SELECT nm.student_id, nm.notif_no, nm.type, nm.content
FROM notification_message AS nm
WHERE nm.student_id = 821
ORDER BY nm.notif_no DESC
LIMIT 1;

\echo 'trg_application_guard rejects applications that break a business rule,'
\echo 'e.g. the creator applying to their own project:'

DO $$
BEGIN
  INSERT INTO application (student_id, project_id, status, applied_on)
  VALUES (821, current_setting('demo.project')::int, 'pending', CURRENT_DATE);
EXCEPTION
  WHEN check_violation THEN
    RAISE NOTICE 'Rejected by trg_application_guard: %', SQLERRM;
END;
$$;

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
\echo
\echo '=================================================================================='
\echo ' Step 6. The creator accepts Leo into team 1'
\echo '=================================================================================='

UPDATE application
SET status = 'accepted'
WHERE student_id = 168 AND project_id = :demo_project AND status = 'pending';

INSERT INTO membership (project_id, student_id, team_no, role, joined_at)
VALUES (:demo_project, 168, 1, 'Developer', CURRENT_DATE);

\echo 'The application notification now says "accepted" (trg_application_status) and a'
\echo 'team notification was added (trg_membership_created):'

SELECT nm.student_id, nm.notif_no, nm.type, nm.content, nm.is_read
FROM notification_message AS nm
WHERE nm.student_id = 168 AND nm.related_project_id = :demo_project
ORDER BY nm.notif_no;

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
\echo
\echo '=================================================================================='
\echo ' Step 7. Student side: another student raises a skill level'
\echo '=================================================================================='

-- A student with Web Development at level 2 and JavaScript at level 2 or more:
-- they do not qualify yet for the demo project.
SELECT ss.student_id AS raise_student
FROM student_skill AS ss
JOIN student_skill AS js ON js.student_id = ss.student_id
                        AND js.skill_id = 13
                        AND js.proficiency >= 2
WHERE ss.skill_id = 4
  AND ss.proficiency = 2
  AND ss.student_id NOT IN (168, 821)
ORDER BY ss.student_id
LIMIT 1 \gset

SELECT s.student_id, s.first_name || ' ' || s.last_name AS student,
       student_qualifies(s.student_id, :demo_project) AS qualifies_now,
       (SELECT COUNT(*) FROM notification AS n
        WHERE n.student_id = s.student_id AND n.type = 'match') AS match_notifications
FROM student AS s
WHERE s.student_id = :raise_student;

SELECT COALESCE(MAX(n.notif_no), 0) AS raise_last_notif
FROM notification AS n
WHERE n.student_id = :raise_student \gset

\echo 'UPDATE student_skill SET proficiency = 3 (Web Development) -> trg_student_skill_match'

UPDATE student_skill
SET proficiency = 3
WHERE student_id = :raise_student AND skill_id = 4;

SELECT s.student_id, s.first_name || ' ' || s.last_name AS student,
       student_qualifies(s.student_id, :demo_project) AS qualifies_now,
       (SELECT COUNT(*) FROM notification AS n
        WHERE n.student_id = s.student_id AND n.type = 'match') AS match_notifications
FROM student AS s
WHERE s.student_id = :raise_student;

\echo 'New match notifications of that student (the demo project and any other open'
\echo 'project they now qualify for):'

SELECT nm.student_id, nm.notif_no, nm.content, nm.created_at
FROM notification_message AS nm
WHERE nm.student_id = :raise_student
  AND nm.type = 'match'
  AND nm.notif_no > :raise_last_notif
ORDER BY nm.notif_no;

\echo 'Lowering a level never creates notifications:'

UPDATE student_skill
SET proficiency = 2
WHERE student_id = :raise_student AND skill_id = 4;

SELECT COUNT(*) AS match_notifications_after_lowering
FROM notification AS n
WHERE n.student_id = :raise_student AND n.type = 'match';

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
\echo
\echo '=================================================================================='
\echo ' Step 8. ROLLBACK: the demo leaves no trace'
\echo '=================================================================================='

ROLLBACK;

SELECT (SELECT COUNT(*) FROM project) - :projects_before AS projects_added,
       (SELECT COUNT(*) FROM notification) - :notifications_before AS notifications_added,
       (SELECT COUNT(*) FROM project WHERE title = 'DEMO Campus Market App') AS demo_projects_left;

-- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
