/**********************************************************************************
 * CSC 3326                         Database Systems                    Fall 2026 *
 *                                                                                *
 * PostgreSQL aggregation queries on the GoStartup database.                      *
 *                                                                                *
 * Team 11, last updated: Nov 29, 2026                                            *
 * Usage: psql -d gostartup -a -f ziad_belcadi_team_11_aggregation_queries.sql -U *
 **********************************************************************************/


-- Query 11: Most Applied-To Projects
-- Display the 10 projects that received the most applications.

SELECT p.project_id, p.title, COUNT(a.student_id) AS num_applications
FROM project AS p
LEFT OUTER JOIN application AS a ON a.project_id = p.project_id
GROUP BY p.project_id, p.title
ORDER BY num_applications DESC, p.project_id ASC
LIMIT 10;


-- Query 12: Application Status Breakdown
-- Display the number and percentage of applications for each status.

SELECT a.status, COUNT(*) AS num_applications,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM application), 1) AS percentage
FROM application AS a
GROUP BY a.status
ORDER BY num_applications DESC;


-- Query 13: Popular Skills
-- Display skills held by at least 150 students, with their average proficiency.

SELECT sk.skill_name, sk.category, COUNT(ss.student_id) AS num_students,
       ROUND(AVG(ss.proficiency), 2) AS avg_proficiency
FROM skill AS sk
JOIN student_skill AS ss ON ss.skill_id = sk.skill_id
GROUP BY sk.skill_id, sk.skill_name, sk.category
HAVING COUNT(ss.student_id) >= 150
ORDER BY num_students DESC;


-- Query 14: Skills per Category
-- Display the number of skills and sub-skills in each category.

SELECT sk.category, COUNT(*) AS num_skills, COUNT(sk.parent_skill_id) AS num_subskills
FROM skill AS sk
GROUP BY sk.category
ORDER BY num_skills DESC, sk.category ASC;


-- Query 15: Sponsorship by Organization Type
-- Display the number of organizations and sponsored projects for each organization type.

SELECT o.org_type, COUNT(DISTINCT o.org_id) AS num_organizations,
       COUNT(p.project_id) AS num_projects
FROM organization AS o
LEFT OUTER JOIN project AS p ON p.sponsor_id = o.sponsor_id
GROUP BY o.org_type
ORDER BY num_projects DESC, o.org_type ASC;


-- Query 16: Most In-Demand Skills
-- Display the 10 skills required by the most open projects, with the average minimum proficiency.

SELECT sk.skill_name, COUNT(*) AS num_open_projects,
       ROUND(AVG(pr.min_proficiency), 2) AS avg_min_proficiency
FROM project_requirement AS pr
JOIN project AS p ON p.project_id = pr.project_id
JOIN skill AS sk ON sk.skill_id = pr.skill_id
WHERE p.status = 'open'
GROUP BY sk.skill_id, sk.skill_name
ORDER BY num_open_projects DESC, sk.skill_name ASC
LIMIT 10;


-- Query 17: Most Active Endorsers
-- Display faculty members who gave more endorsements than the faculty average.

SELECT f.faculty_name, f.department, COUNT(*) AS num_endorsements
FROM faculty AS f
JOIN endorsement AS e ON e.faculty_id = f.faculty_id
GROUP BY f.faculty_id, f.faculty_name, f.department
HAVING COUNT(*) > (SELECT AVG(cnt)
                   FROM (SELECT COUNT(*) AS cnt
                         FROM endorsement
                         GROUP BY faculty_id) AS per_faculty)
ORDER BY num_endorsements DESC, f.faculty_name ASC;


-- Query 18: Team Size by Project Type
-- Display the number of teams, the average team size, and the largest team for each project type.

SELECT p.project_type, COUNT(*) AS num_teams,
       ROUND(AVG(t.team_size), 2) AS avg_team_size, MAX(t.team_size) AS largest_team
FROM (SELECT m.project_id, m.team_no, COUNT(*) AS team_size
      FROM membership AS m
      GROUP BY m.project_id, m.team_no) AS t
JOIN project AS p ON p.project_id = t.project_id
GROUP BY p.project_type
ORDER BY p.project_type ASC;


-- Query 19: Most Active Applicants
-- Display students with at least 3 applications, how many were accepted, and their first and last application dates.

SELECT s.student_id, s.first_name, s.last_name, COUNT(*) AS total_applications,
       SUM(CASE WHEN a.status = 'accepted' THEN 1 ELSE 0 END) AS accepted,
       MIN(a.applied_on) AS first_application, MAX(a.applied_on) AS last_application
FROM student AS s
JOIN application AS a ON a.student_id = s.student_id
GROUP BY s.student_id, s.first_name, s.last_name
HAVING COUNT(*) >= 3
ORDER BY accepted DESC, total_applications DESC, s.student_id ASC
LIMIT 15;


-- Query 20: Notification Summary
-- Display the total number of notifications, the unread ones, and the latest date for each type.

SELECT n.type, COUNT(*) AS total, SUM(1 - n.is_read) AS unread, MAX(n.created_at) AS latest
FROM notification AS n
GROUP BY n.type
ORDER BY total DESC;
