"""Aggregation queries Q11-Q20 shown on the insights page.

The SQL text of every query is copied verbatim from
database/ziad_belcadi_team_11_aggregation_queries.sql (from SELECT to the final
semicolon); the title comes from the "Query NN: ..." comment and the
description from the comment line below it.

``chart`` names the label column and the value column used for the bar chart
of the page (None when the result is not suited to a bar chart).

Owner: BE-2. Contract: docs/CONTRACT.md section 8.8.
"""

QUERIES = [
    {
        "id": 11,
        "title": "Most Applied-To Projects",
        "description": "Display the 10 projects that received the most applications.",
        "sql": """SELECT p.project_id, p.title, COUNT(a.student_id) AS num_applications
FROM project AS p
LEFT OUTER JOIN application AS a ON a.project_id = p.project_id
GROUP BY p.project_id, p.title
ORDER BY num_applications DESC, p.project_id ASC
LIMIT 10;""",
        "chart": {"label": "title", "value": "num_applications"},
    },
    {
        "id": 12,
        "title": "Application Status Breakdown",
        "description": "Display the number and percentage of applications for each status.",
        "sql": """SELECT a.status, COUNT(*) AS num_applications,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM application), 1) AS percentage
FROM application AS a
GROUP BY a.status
ORDER BY num_applications DESC;""",
        "chart": {"label": "status", "value": "percentage"},
    },
    {
        "id": 13,
        "title": "Popular Skills",
        "description": "Display skills held by at least 150 students, with their average proficiency.",
        "sql": """SELECT sk.skill_name, sk.category, COUNT(ss.student_id) AS num_students,
       ROUND(AVG(ss.proficiency), 2) AS avg_proficiency
FROM skill AS sk
JOIN student_skill AS ss ON ss.skill_id = sk.skill_id
GROUP BY sk.skill_id, sk.skill_name, sk.category
HAVING COUNT(ss.student_id) >= 150
ORDER BY num_students DESC;""",
        "chart": {"label": "skill_name", "value": "num_students"},
    },
    {
        "id": 14,
        "title": "Skills per Category",
        "description": "Display the number of skills and sub-skills in each category.",
        "sql": """SELECT sk.category, COUNT(*) AS num_skills, COUNT(sk.parent_skill_id) AS num_subskills
FROM skill AS sk
GROUP BY sk.category
ORDER BY num_skills DESC, sk.category ASC;""",
        "chart": {"label": "category", "value": "num_skills"},
    },
    {
        "id": 15,
        "title": "Sponsorship by Organization Type",
        "description": "Display the number of organizations and sponsored projects for each organization type.",
        "sql": """SELECT o.org_type, COUNT(DISTINCT o.org_id) AS num_organizations,
       COUNT(p.project_id) AS num_projects
FROM organization AS o
LEFT OUTER JOIN project AS p ON p.sponsor_id = o.sponsor_id
GROUP BY o.org_type
ORDER BY num_projects DESC, o.org_type ASC;""",
        "chart": {"label": "org_type", "value": "num_projects"},
    },
    {
        "id": 16,
        "title": "Most In-Demand Skills",
        "description": "Display the 10 skills required by the most open projects, with the average minimum proficiency.",
        "sql": """SELECT sk.skill_name, COUNT(*) AS num_open_projects,
       ROUND(AVG(pr.min_proficiency), 2) AS avg_min_proficiency
FROM project_requirement AS pr
JOIN project AS p ON p.project_id = pr.project_id
JOIN skill AS sk ON sk.skill_id = pr.skill_id
WHERE p.status = 'open'
GROUP BY sk.skill_id, sk.skill_name
ORDER BY num_open_projects DESC, sk.skill_name ASC
LIMIT 10;""",
        "chart": {"label": "skill_name", "value": "num_open_projects"},
    },
    {
        "id": 17,
        "title": "Most Active Endorsers",
        "description": "Display faculty members who gave more endorsements than the faculty average.",
        "sql": """SELECT f.faculty_name, f.department, COUNT(*) AS num_endorsements
FROM faculty AS f
JOIN endorsement AS e ON e.faculty_id = f.faculty_id
GROUP BY f.faculty_id, f.faculty_name, f.department
HAVING COUNT(*) > (SELECT AVG(cnt)
                   FROM (SELECT COUNT(*) AS cnt
                         FROM endorsement
                         GROUP BY faculty_id) AS per_faculty)
ORDER BY num_endorsements DESC, f.faculty_name ASC;""",
        "chart": {"label": "faculty_name", "value": "num_endorsements"},
    },
    {
        "id": 18,
        "title": "Team Size by Project Type",
        "description": "Display the number of teams, the average team size, and the largest team for each project type.",
        "sql": """SELECT p.project_type, COUNT(*) AS num_teams,
       ROUND(AVG(t.team_size), 2) AS avg_team_size, MAX(t.team_size) AS largest_team
FROM (SELECT m.project_id, m.team_no, COUNT(*) AS team_size
      FROM membership AS m
      GROUP BY m.project_id, m.team_no) AS t
JOIN project AS p ON p.project_id = t.project_id
GROUP BY p.project_type
ORDER BY p.project_type ASC;""",
        "chart": {"label": "project_type", "value": "avg_team_size"},
    },
    {
        "id": 19,
        "title": "Most Active Applicants",
        "description": "Display students with at least 3 applications, how many were accepted, and their first and last application dates.",
        "sql": """SELECT s.student_id, s.first_name, s.last_name, COUNT(*) AS total_applications,
       SUM(CASE WHEN a.status = 'accepted' THEN 1 ELSE 0 END) AS accepted,
       MIN(a.applied_on) AS first_application, MAX(a.applied_on) AS last_application
FROM student AS s
JOIN application AS a ON a.student_id = s.student_id
GROUP BY s.student_id, s.first_name, s.last_name
HAVING COUNT(*) >= 3
ORDER BY accepted DESC, total_applications DESC, s.student_id ASC
LIMIT 15;""",
        "chart": None,
    },
    {
        "id": 20,
        "title": "Notification Summary",
        "description": "Display the total number of notifications, the unread ones, and the latest date for each type.",
        "sql": """SELECT n.type, COUNT(*) AS total, SUM(1 - n.is_read) AS unread, MAX(n.created_at) AS latest
FROM notification AS n
GROUP BY n.type
ORDER BY total DESC;""",
        "chart": {"label": "type", "value": "total"},
    },
]

# The 16 tables of the schema, in the order of the setup script.
TABLES = [
    "student", "student_interest", "skill", "student_skill", "sponsor", "faculty",
    "organization", "project", "student_project", "startup_project",
    "project_requirement", "application", "team", "membership", "notification",
    "endorsement",
]

# Row count of every table in one statement (one scalar sub-query per table).
TABLE_COUNTS_SQL = """SELECT (SELECT COUNT(*) FROM student) AS student,
       (SELECT COUNT(*) FROM student_interest) AS student_interest,
       (SELECT COUNT(*) FROM skill) AS skill,
       (SELECT COUNT(*) FROM student_skill) AS student_skill,
       (SELECT COUNT(*) FROM sponsor) AS sponsor,
       (SELECT COUNT(*) FROM faculty) AS faculty,
       (SELECT COUNT(*) FROM organization) AS organization,
       (SELECT COUNT(*) FROM project) AS project,
       (SELECT COUNT(*) FROM student_project) AS student_project,
       (SELECT COUNT(*) FROM startup_project) AS startup_project,
       (SELECT COUNT(*) FROM project_requirement) AS project_requirement,
       (SELECT COUNT(*) FROM application) AS application,
       (SELECT COUNT(*) FROM team) AS team,
       (SELECT COUNT(*) FROM membership) AS membership,
       (SELECT COUNT(*) FROM notification) AS notification,
       (SELECT COUNT(*) FROM endorsement) AS endorsement"""
