# GoStartup - Requirements Specification

CSC 3326 Database Systems, Fall 2026, Team 11

GoStartup is a web prototype (Flask + PostgreSQL) where AUI students keep a skill
profile, publish course or startup project ideas, find projects that fit their skills,
apply, and build teams. Faculty members endorse student skills and sponsor projects.
The core of the system is a **trigger-based matching notification**: when a project is
published (or re-opened), PostgreSQL itself finds every student whose skill profile
satisfies the project's requirements and notifies them.

This document lists the functional requirements (FR) and non-functional requirements
(NFR) as numbered specifications. Each one has a statement, an acceptance criterion and
the place where it is implemented (Flask endpoint and/or SQL object). Endpoint names are
the `url_for` names defined in `docs/CONTRACT.md` section 8; SQL objects are defined in
`database/team_11_triggers_and_functions.sql`.

Actors:

| Actor | Description |
|---|---|
| Visitor | Not signed in. Can browse public pages (landing, projects, skills, insights). |
| Student | Row of `student`. Keeps a profile, creates projects, applies, joins teams, receives notifications. |
| Project owner | The student who created a project (`project.creator_id`). Manages its applications and teams. |
| Faculty member | Row of `faculty`. Browses students and projects, endorses student skills, sees the projects they sponsor. |

---

## 1. Functional requirements

### 1.1 Accounts and access

**FR-1 Sign in with an AUI email.**
A visitor signs in by entering an email address ending in `@aui.ma`. If the email
belongs to a student the session kind is `student`; otherwise, if it belongs to a faculty
member, the kind is `faculty`. A "Sign in as faculty" choice on the form looks only in the
faculty table (needed for the two addresses that exist in both tables).
*Acceptance:* `leo.silva@aui.ma` signs in as student 168 and lands on the dashboard;
`amara.okafor@aui.ma` signs in as faculty 1; an unknown or non-AUI email shows an error
and no session is created.
*Implemented in:* `auth.login`, `app/security.py` (`login_user`).

**FR-2 Student registration.**
A visitor creates a student account with first name, last name, AUI email and birth
date. The new `student_id` is `MAX(student_id) + 1`. The email must be unique among
students and faculty. After registration the student is signed in and sent to the
profile page.
*Acceptance:* submitting valid data inserts one `student` row and redirects to `/profile`;
an invalid email, a duplicate email, a missing name or an invalid/future birth date
re-displays the form with the entered values and a message next to the faulty field.
*Implemented in:* `auth.register`; enforced also by `chk_student_email` and the UNIQUE
constraint on `student.email`.

**FR-3 Sign out.**
A signed-in user can sign out from every page (POST form in the navigation bar).
*Acceptance:* after sign-out the session is empty and protected pages redirect to the
sign-in page.
*Implemented in:* `auth.logout`.

**FR-4 Role-based access control.**
Pages are restricted by role: student-only pages (profile, notifications, project
creation, applications), faculty-only actions (endorse), owner-only pages (edit and
manage a project), and pages for any signed-in user (dashboard, student directory and
profiles). Visitors are redirected to sign-in; signed-in users without the right role
get a 403 page.
*Acceptance:* a faculty member opening `/profile` gets 403; a student opening the manage
page of another student's project gets 403; a visitor opening `/dashboard` is redirected
to `/login?next=/dashboard` and returns there after signing in.
*Implemented in:* `app/security.py` (`login_required`, `student_required`,
`faculty_required`) and owner checks in `projects.edit`, `projects.manage` and the
project management POST endpoints.

### 1.2 Student skill profile

**FR-5 View and edit personal information.**
A student sees their profile and can update first name, last name and birth date. The
email is the login identifier and cannot be changed.
*Acceptance:* the update is saved and confirmed with a message; invalid values are
rejected with a message and nothing is saved.
*Implemented in:* `students.profile`, `students.update_info`.

**FR-6 Manage skills with a proficiency level.**
A student adds a skill from the catalog with a proficiency from 1 (Beginner) to 5
(Expert), changes the level of a skill they already listed, or removes it. Adding a skill
that is already listed updates its level (upsert). Removing a skill also removes the
faculty endorsements of that skill for that student.
Adding a skill or raising its level can make the student match open projects: they are
notified automatically (FR-17 b) and the confirmation message says how many.
*Acceptance:* the profile lists each skill with its category, parent skill, level and
number of endorsements; levels outside 1-5 are rejected (also by `chk_proficiency`).
*Implemented in:* `students.save_skill` (`INSERT ... ON CONFLICT (student_id, skill_id)
DO UPDATE`), `students.delete_skill`.

**FR-7 Manage interests.**
A student adds free-text interests (1-50 characters) and removes them.
*Acceptance:* a duplicate interest is refused with a warning (primary key
`(student_id, interest)`); the list is shown alphabetically.
*Implemented in:* `students.add_interest`, `students.delete_interest`.

**FR-8 Skill catalog with hierarchy.**
Anyone can browse the skill catalog grouped by category. Sub-skills are shown under
their parent skill (e.g. JavaScript > TypeScript, Machine Learning > Deep Learning >
Natural Language Processing), with the number of students holding each skill and the
number of open projects requiring it.
*Acceptance:* all 40 skills appear exactly once with their depth and full path; the path
is computed in SQL with `WITH RECURSIVE`.
*Implemented in:* `skills.catalog`.

**FR-9 Student directory.**
Signed-in users (mainly faculty and project owners) search students by name or email,
by skill and by minimum proficiency in that skill. Results are paginated (20 per page).
*Acceptance:* searching skill "SQL Databases" with minimum proficiency 4 lists only
students whose `student_skill.proficiency >= 4` for skill 3, ordered by proficiency.
*Implemented in:* `students.directory`.

**FR-10 Public student profile.**
Signed-in users view another student's profile: skills with levels and endorsement
counts, interests, endorsements received, projects created and team memberships.
*Acceptance:* `/students/168` shows Leo Silva's 7 skills and the endorsement of
"SQL Databases" by Dr. Amara Okafor; an unknown id returns 404.
*Implemented in:* `students.view`.

**FR-11 Faculty endorsement of skills.**
A faculty member endorses a skill that a student has claimed and that this faculty
member has not endorsed yet. The student receives a notification.
*Acceptance:* the endorsement row is inserted with today's date; a second endorsement
of the same skill by the same faculty member is refused (primary key); endorsing a skill
the student has not claimed is refused; the student gets a `system` notification
"Dr. X endorsed your Y skill.".
*Implemented in:* `students.endorse`; trigger `trg_endorsement_created`.

### 1.3 Projects

**FR-12 Create a project.**
A student publishes a project: title, description, deadline (today or later), type
(student course project with a course name, or startup project with a company name),
optional sponsor (a faculty member or an organization), and a list of required skills,
each with a minimum proficiency and a mandatory flag (at least one requirement). The
project row, its subtype row, its requirements, its first team and the creator's
membership as "Project Lead" are created in **one transaction**.
*Acceptance:* after submission the project is `open`, the creator is the Project Lead of
team 1, and the confirmation message tells how many matching students were notified; if
any statement fails nothing is saved and the form is shown again with the entered values.
*Implemented in:* `projects.new`; trigger `trg_requirement_match` (FR-17).

**FR-13 Edit a project.**
The owner edits title, description, deadline, course or company name, sponsor, status
(`open`, `in_progress`, `completed`) and the requirements. The project type cannot change.
*Acceptance:* changes are saved in one transaction; re-opening a project or adding
requirements notifies newly matching students (FR-17); a non-owner gets 403.
*Implemented in:* `projects.edit`; triggers `trg_requirement_match`, `trg_project_reopened`.

**FR-14 Browse and search projects.**
Anyone browses projects (12 per page) with a text search on title and description, and
filters by required skill, project type and status (default: open). A signed-in student
can restrict the list to projects they qualify for and sort by match score; everyone can
sort by newest or by deadline.
*Acceptance:* each card shows title, description, type, course/company, creator, sponsor,
deadline, required skills, number of applications and (for students) the match score.
*Implemented in:* `projects.list`; functions `project_match_score`, `student_qualifies`.

**FR-15 Project details with requirement fit.**
The project page shows all information, the sponsor, the requirements with, for a
student viewer, their own level and whether each requirement is met, the teams and their
members, application counts, and an Apply button when applying is allowed (otherwise the
reason).
*Acceptance:* for student 1 on project 3, the page shows match score 33%, requirement
"Project Management >= 3 (mandatory)" met and "Public Speaking >= 3 (mandatory)" not met.
*Implemented in:* `projects.detail`.

**FR-16 Match score and qualification.**
The match score of a student for a project is `100 * (requirements met) / (all
requirements)`, rounded to an integer, where a requirement is met when the student's
proficiency in that skill is at least `min_proficiency`. A student *qualifies* when every
mandatory requirement is met and at least one requirement is met.
*Acceptance:* `project_match_score(1, 3)` returns 33 and `student_qualifies(1, 3)` returns
false; both return NULL for a NULL student; the score is NULL for a project without
requirements.
*Implemented in:* SQL functions `project_match_score(int, int)` and
`student_qualifies(int, int)`.

**FR-17 Trigger-based matching notifications (core feature).**
Matching runs inside PostgreSQL, in both directions:
(a) project side - when a project becomes visible to matching students (its requirements
are inserted or changed, or its status changes back to `open`), the database inserts one
`match` notification for every qualifying student, except the creator, current members,
current applicants and students who were already notified about that project.
Requirement triggers are **deferred to COMMIT**, so a new project is evaluated once all
its requirements exist;
(b) student side - when a student adds a skill or raises its level, the database
notifies that student about every open project they now qualify for (same exclusions).
Projects that are not open or whose deadline has passed are never announced, and a
student is notified at most once per project.
*Acceptance:* creating a project that requires SQL Databases >= 3 (mandatory) and Python
>= 2 notifies exactly the students for whom `student_qualifies` is true (about 450 students
in the sample data); calling the function a second time inserts 0 rows; a student raising a
skill level receives notifications only for newly matching projects; the demo script
shows the generated notifications and rolls everything back.
*Implemented in:* `notify_matching_students(int)`, `notify_student_matches(int)`,
constraint trigger `trg_requirement_match` on `project_requirement` (AFTER INSERT OR
UPDATE, DEFERRABLE INITIALLY DEFERRED), trigger `trg_project_reopened` on `project`,
trigger `trg_student_skill_match` on `student_skill`, helper `next_notif_no(int)`;
demonstration in `database/team_11_trigger_demo.sql`.

**FR-18 Recommended projects.**
The student dashboard recommends up to 6 open projects (deadline not passed) that the
student did not create, is not a member of and has not applied to, ranked by
qualification and match score.
*Acceptance:* only projects with a score above 0 are listed, best first.
*Implemented in:* `main.dashboard`.

### 1.4 Applications and teams

**FR-19 Apply to a project.**
A student applies to a project that is open, whose deadline has not passed, that they do
not own, are not a member of and have not applied to yet. The application starts as
`pending`.
*Acceptance:* the application row is inserted with today's date; the applicant gets an
`application` notification ("... is under review.") and the owner gets a `system`
notification "New application from <name> to "<title>"."; invalid applications are
refused by the application and, as a safety net, by the database.
*Implemented in:* `applications.apply`; triggers `trg_application_guard` (BEFORE INSERT)
and `trg_application_created`.

**FR-20 Track and withdraw my applications.**
A student lists their applications (filter by status) with project information and, when
accepted, their team and role. A pending application can be withdrawn.
*Acceptance:* withdrawing deletes the application and its `application` notification so
the notification list never says "under review" for a withdrawn application.
*Implemented in:* `applications.mine`, `applications.withdraw`; trigger
`trg_application_withdrawn`.

**FR-21 Review applications.**
The owner sees all applications of a project with the applicant's match score and
qualification, and accepts or rejects pending ones. Accepting places the student in an
existing team or a new team, with a role (default "Member"); the status change and the
membership are written in **one transaction**.
*Acceptance:* after acceptance the application is `accepted`, a `membership` row exists,
and the student's application notification now reads "... was accepted." (re-flagged as
unread) plus a `team` notification "You joined team X."; after rejection it reads
"... was rejected.".
*Implemented in:* `projects.manage`, `projects.accept`, `projects.reject`; triggers
`trg_application_status`, `trg_membership_created`.

**FR-22 Manage teams.**
The owner creates additional teams (team number = per-project `MAX + 1`) and removes
members other than themselves. Removing a member also marks their application as
`rejected` (one transaction).
*Acceptance:* the owner cannot remove themselves; the removed student's `team`
notification is deleted (trigger) and their application notification reads "... was
rejected.".
*Implemented in:* `projects.create_team`, `projects.remove_member`; trigger
`trg_membership_removed`.

### 1.5 Notifications, dashboards and reports

**FR-23 Notification center.**
A student lists their notifications (all or unread, 20 per page, newest first) with the
message text derived by the `notification_message` view, links to the related project,
and can mark one or all as read.
*Acceptance:* the counts of all and unread notifications are shown; marking as read sets
`is_read = 1`.
*Implemented in:* `notifications.list`, `notifications.mark_read`,
`notifications.mark_all_read`; view `notification_message`.

**FR-24 Live unread badge.**
The navigation bar shows the number of unread notifications of the signed-in student and
refreshes it periodically without reloading the page.
*Acceptance:* `GET /api/notifications/unread-count` returns `{"unread": n}`; the badge is
hidden when n = 0.
*Implemented in:* `api.unread_count`, `static/js/app.js`, context variable `unread_count`.

**FR-25 Student dashboard.**
A signed-in student sees counters (unread notifications, pending and accepted
applications, projects created, teams, skills, endorsements), recommended projects
(FR-18), recent notifications, their projects with pending-application counts and the
number of students notified, and their team memberships.
*Implemented in:* `main.dashboard` (template `dashboard.html`).

**FR-26 Faculty dashboard.**
A signed-in faculty member sees counters (endorsements given, students endorsed,
sponsored projects), their recent endorsements, the projects they sponsor and a link to
the student directory.
*Implemented in:* `main.dashboard` (template `dashboard_faculty.html`).

**FR-27 Landing page.**
Visitors see platform statistics, featured open projects and the most common skills,
with links to sign in and register. Signed-in users are redirected to their dashboard.
*Implemented in:* `main.index`.

**FR-28 Insights (aggregation queries).**
Anyone can open the insights page showing the results of the ten aggregation queries
Q11-Q20 of `database/ziad_belcadi_team_11_aggregation_queries.sql`, each with its title,
description, result table and the SQL text, plus the row count of every table.
*Acceptance:* the SQL executed is identical to the file; each query renders its columns
and rows.
*Implemented in:* `insights.index`.

**FR-29 Live updates.**
When the database changes, whoever changes it (a user of the app, psql, pgAdmin, a teammate
on a shared server), every open page that shows the changed data refreshes by itself,
without the user reloading. The unread-notification badge updates at once. A page where the
user is typing in a form is not reloaded; it offers a Refresh button instead.
*Acceptance:* a committed `UPDATE` made in psql on a table shown by an open page reaches the
page within a few seconds; a rolled-back change sends nothing; typed form input is never lost.
*Implemented in:* triggers `trg_realtime_<table>` and function `trg_fn_realtime_change()`
(`LISTEN`/`NOTIFY` channel `gostartup_changes`), `app/realtime.py`, `api.events`
(`GET /api/events`, Server-Sent Events), `static/js/live.js`; tested by
`tests/realtime_check.py`.

**FR-30 Database section (add, edit, delete from the front end).**
On the computer that runs GoStartup, anyone can open the Database section without signing in.
They can list, search, add, edit and delete the rows of every table, with forms built from the
database's catalog: foreign keys as drop-down lists, CHECK lists as choices, rules shown, and
empty integer keys numbered automatically. Every change goes through the schema's constraints
and triggers, and PostgreSQL's error message is shown when a change is refused. Devices that
connect over the network are refused (403).
*Acceptance:* a student, skill, student skill, notification and team can be added; an invalid
email and a proficiency of 9 are refused with the constraint name; an application to a
completed project is refused by `trg_application_guard`; rows can be edited and deleted; a
request from another address gets 403.
*Implemented in:* `admin.index`, `admin.table_rows`, `admin.new_row`, `admin.edit_row`,
`admin.delete_row` (`app/routes/admin.py`), `app/admin_schema.py`; tested by
`tests/admin_check.py`.

---

## 2. Non-functional requirements

**NFR-1 Data integrity in the database.**
All business rules expressible declaratively are enforced by PostgreSQL: primary and
foreign keys, CHECK constraints (email domain, proficiency 1-5, status and type values,
notification content/project consistency), UNIQUE emails and skill names. Rules involving
several tables are enforced by triggers (application guard).
*Acceptance:* inserting an invalid row directly in psql fails with a constraint error.
*Implemented in:* `database/ziad_belcadi_team_11_database_setup.sql`,
`database/team_11_triggers_and_functions.sql`.

**NFR-2 Atomic multi-step operations.**
Operations that write several rows (create project, edit project, accept application,
remove member, remove skill) run in a single transaction; on any error everything is
rolled back and the user sees a message.
*Implemented in:* `app/db.py` (`transaction()`), routes listed above.

**NFR-3 SQL injection protection.**
Every SQL statement uses psycopg parameters (`%s`); no user value is ever concatenated
into SQL. Dynamic ORDER BY clauses are chosen from fixed whitelists.
*Implemented in:* all route modules; review rule in `docs/CONTRACT.md` section 5.

**NFR-4 Web security.**
Every POST form carries a per-session CSRF token checked before the request is handled;
Jinja2 auto-escaping prevents XSS; the session cookie is signed, HttpOnly and SameSite=Lax;
redirect targets (`next`) must be relative paths; secrets (database password,
`SECRET_KEY`) live in an untracked `.env` file.
*Implemented in:* `app/security.py`, `app/utils.py` (`is_safe_url`), `config.py`, `.env.example`.

**NFR-5 Performance.**
List pages are paginated (projects 12, students 20, notifications 20 per page) and
indexes exist on the foreign-key and filter columns used by the queries (e.g.
`student_skill(skill_id, proficiency)`, `notification(student_id, is_read)`). With the
sample data (1,232 students, 320 projects, 13,170 notifications) every page renders in
under 0.5 s on a laptop, and the matching trigger for a new project completes in under
0.2 s.
*Implemented in:* `database/team_11_triggers_and_functions.sql` (indexes), routes.

**NFR-6 Usability.**
Every action gives feedback (success/error message); forms keep the entered values and
show errors next to the fields; dates are displayed as "Dec 5, 2026"; destructive actions
ask for confirmation; empty lists show an explanatory message with a next step.
*Implemented in:* templates, `_macros.html`, `static/js/app.js`.

**NFR-7 Responsive and accessible interface.**
The layout works from 375 px (phone) to desktop widths; forms use `<label>` elements,
buttons and links are keyboard accessible, colour is never the only carrier of
information (badges also have text), and contrast meets WCAG AA for body text.
*Implemented in:* `static/css/style.css`, `static/css/projects.css`, templates.

**NFR-8 Simple, course-aligned technology.**
Python 3 + Flask 3 + psycopg 3 with raw SQL (no ORM), server-rendered Jinja2 templates,
hand-written CSS and small vanilla JavaScript: no CDN, no build step, no external
services. The app starts with `python run.py`.
*Implemented in:* `requirements.txt`, `run.py`, whole code base.

**NFR-9 Reliability and error handling.**
One database connection per request, closed (and rolled back if not committed) at the
end of the request. Database constraint violations are caught and shown as messages
instead of crashing. 400, 403, 404, 405 and 500 errors show a friendly error page.
*Implemented in:* `app/db.py`, `app/__init__.py`, `templates/errors/error.html`.

**NFR-10 Maintainability and configuration.**
Code is organised in blueprints; configuration comes from environment variables; SQL
scripts are idempotent (`CREATE OR REPLACE`, `DROP TRIGGER IF EXISTS`,
`CREATE INDEX IF NOT EXISTS`) so they can be re-run safely.
*Implemented in:* `config.py`, `app/routes/`, `database/team_11_triggers_and_functions.sql`.

**NFR-11 Demonstrability.**
The matching trigger can be demonstrated in class without changing data: the demo script
runs inside `BEGIN ... ROLLBACK`.
*Implemented in:* `database/team_11_trigger_demo.sql`.

**NFR-12 Privacy (prototype level).**
Student emails and profiles are visible only to signed-in users; visitors see only
project information and aggregated statistics.
*Implemented in:* decorators on `students.directory` and `students.view`.

---

## 3. Student Skill Profile Schema

The skill profile of a student is spread over five tables. It is the input of the
matching functions (FR-16, FR-17) and of the endorsement feature (FR-11).

```
student 1 ──< student_skill >── 1 skill ──┐ parent_skill_id (self reference, 0..1)
   │  1                                  └──< skill (sub-skills)
   ├──< student_interest
   └──< endorsement >── 1 faculty      (endorsement also references skill)
```

### 3.1 `student`

| Column | Type | Constraints |
|---|---|---|
| `student_id` | `int` | PRIMARY KEY (no sequence: new id = `MAX(student_id) + 1`) |
| `first_name` | `varchar(30)` | NOT NULL |
| `last_name` | `varchar(30)` | NOT NULL |
| `email` | `varchar(50)` | NOT NULL, UNIQUE, `CHECK (email LIKE '%_@aui.ma')` |
| `birth_date` | `date` | NOT NULL |

Example: `(168, 'Leo', 'Silva', 'leo.silva@aui.ma', '2003-08-25')`.
The email is the sign-in identifier (no password column: prototype limitation).

### 3.2 `skill` (catalog with hierarchy)

| Column | Type | Constraints |
|---|---|---|
| `skill_id` | `int` | PRIMARY KEY |
| `skill_name` | `varchar(50)` | NOT NULL, UNIQUE |
| `category` | `varchar(30)` | NOT NULL (e.g. Programming, Data Science, Design) |
| `parent_skill_id` | `int` | NULL for a root skill; FK `is_subskill_of` -> `skill(skill_id)` ON UPDATE CASCADE ON DELETE SET NULL; `CHECK (parent_skill_id <> skill_id)` |

The catalog has 40 skills in 11 categories; 9 of them are sub-skills, e.g.
`(13, 'JavaScript', 'Programming', NULL)` -> `(14, 'React', 'Software Development', 13)`,
`(5, 'Machine Learning', 'Data Science', NULL)` -> `(25, 'Deep Learning', 'Data Science', 5)`
-> `(26, 'Natural Language Processing', 'Data Science', 25)`.
The hierarchy is traversed with `WITH RECURSIVE` (skill catalog page). A sub-skill may
belong to a different category than its parent (React is "Software Development",
JavaScript is "Programming").

### 3.3 `student_skill` (claimed skills with proficiency)

| Column | Type | Constraints |
|---|---|---|
| `student_id` | `int` | PK part, FK `claims` -> `student` ON UPDATE CASCADE ON DELETE CASCADE |
| `skill_id` | `int` | PK part, FK `claimed_in` -> `skill` ON UPDATE CASCADE ON DELETE CASCADE |
| `proficiency` | `smallint` | NOT NULL, `CHECK (proficiency BETWEEN 1 AND 5)` |

Primary key `(student_id, skill_id)`: a student lists a skill at most once, with one
level. Proficiency scale used everywhere in the UI:

| Level | Label | Meaning |
|---|---|---|
| 1 | Beginner | Has followed an introduction |
| 2 | Elementary | Can do simple tasks with help |
| 3 | Intermediate | Works independently on usual tasks |
| 4 | Advanced | Handles complex tasks, helps others |
| 5 | Expert | Reference person for the skill |

Example rows (student 168): `(168, 3, 2)` SQL Databases level 2, `(168, 4, 3)` Web
Development level 3, `(168, 40, 4)` Product Management level 4. The sample data holds
6,131 rows (levels 1-5: 639 / 1,595 / 2,087 / 1,182 / 628).

### 3.4 `student_interest` (multivalued attribute)

| Column | Type | Constraints |
|---|---|---|
| `student_id` | `int` | PK part, FK `has` -> `student` ON UPDATE CASCADE ON DELETE CASCADE |
| `interest` | `varchar(50)` | PK part |

Example: `(168, 'Data Science')`, `(168, 'Machine Learning')`. Interests are free text
(45 distinct values in the sample data, e.g. "Artificial Intelligence", "Entrepreneurship");
they describe what the student likes and are displayed on profiles, but they are not used
by the matching score, which relies only on skills.

### 3.5 `endorsement` (faculty validation of a claimed skill)

| Column | Type | Constraints |
|---|---|---|
| `faculty_id` | `int` | PK part, FK `endorses` -> `faculty` ON UPDATE CASCADE ON DELETE CASCADE |
| `student_id` | `int` | PK part, FK `is_endorsed` -> `student` ON UPDATE CASCADE ON DELETE CASCADE |
| `skill_id` | `int` | PK part, FK `endorsed_in` -> `skill` ON UPDATE CASCADE ON DELETE CASCADE |
| `endorsed_on` | `date` | NOT NULL |

Primary key `(faculty_id, student_id, skill_id)`: a faculty member endorses a given skill
of a given student once. The application only allows endorsing a skill the student has
claimed in `student_skill` (and removing a claimed skill removes its endorsements), so
every endorsement corresponds to a claimed skill. Example: `(1, 168, 3, '2026-10-24')`,
Dr. Amara Okafor endorsed Leo Silva's SQL Databases skill.

### 3.6 How the profile is used in matching

A project lists its needs in `project_requirement(project_id, skill_id, min_proficiency
1-5, is_mandatory 0/1)`. For a student S and a project P:

* requirement R is **met** when `student_skill(S, R.skill_id).proficiency >= R.min_proficiency`
  (a missing skill is not met);
* **match score** = `ROUND(100 * met / total)`; NULL when P has no requirement;
* S **qualifies** for P when all mandatory requirements are met and at least one
  requirement is met.

Example - project 3 "CarbonMate AI" requires Project Management >= 3 (mandatory), Public
Speaking >= 3 (mandatory) and Business Analysis >= 2 (optional). Student 1 has Project
Management at level 3 and neither of the other skills: 1 of 3 requirements met ->
score 33, and does not qualify (a mandatory requirement is missing).

The score feeds the project list, project page, dashboard recommendations and the
owner's application review. Qualification drives the automatic `match` notifications:
`notify_matching_students(P)` computes, in one set-based query over `student_skill`
joined to `project_requirement`, every qualifying student, and inserts their
notification; the triggers call it when requirements are inserted/updated (at COMMIT) and
when a project is re-opened. Symmetrically, `notify_student_matches(S)` runs when a row of
`student_skill` is inserted or its proficiency changes, and notifies S about every open
project S now qualifies for. Matching uses the exact skill only; skill hierarchy (e.g.
React implying JavaScript) and endorsements are displayed but do not change the score
(possible future work).

---

## 4. Known limitations of the prototype

1. No password: anyone who knows an AUI email of the sample data can sign in as that user
   (the schema has no credential column). A real deployment would add authentication
   (e.g. university SSO).
2. Faculty accounts cannot be created from the application (they exist in the data).
3. Projects have no creation date column: "newest" means highest `project_id`.
4. Keys are generated with `MAX(id) + 1`, which is fine for a single-user prototype but
   would need sequences under concurrent use.
5. The `notification_message` view derives the text of an application notification from
   the **current** application status, so the application notification of a student and
   project is kept unique and updated (re-flagged unread) when the status changes.
6. Notifications are stored with a date only (`created_at date`), so notifications of
   the same day are ordered by `notif_no`.
