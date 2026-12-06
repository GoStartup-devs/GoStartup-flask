# GoStartup

**CSC 3326 Database Systems - Fall 2026 - Team 11** (Al Akhawayn University)
Instructor: Dr. Nasser Assem

Team 11: Houssam Eddine El Mansour, Imane Boumhali, Nezar Bahid, Ziad Belcadi, Chaimae Tahir.

GoStartup is a web prototype that connects AUI students with course projects and startup
ideas. Students keep a **skill profile** (skills with a proficiency from 1 to 5, plus
interests), publish projects with **required skills**, browse and apply to projects, and
build teams. Faculty members endorse student skills and sponsor projects.

The highlight is **trigger-based matching**: when a project is published, PostgreSQL itself
finds every student whose skill profile satisfies the project's requirements and sends them a
notification. It also works in the other direction: when a student adds a skill, PostgreSQL
notifies them about the open projects they now qualify for.

GoStartup comes in three forms, all built from the same code:
- a **Windows desktop app**, `GoStartup.exe`: double-click it and it opens in its own window (section 4.1);
- a **web app** that runs in any browser (section 4.2);
- a **phone app**: it can be installed on a phone's home screen as a Progressive Web App (section 8).

Documents:
- [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md): numbered requirements FR-1...FR-28 and NFR-1...NFR-12, and the student skill profile schema.
- [docs/DESIGN.md](docs/DESIGN.md): the user-interface design specification.
- [docs/CONTRACT.md](docs/CONTRACT.md): the technical contract (routes, data passed to the templates, SQL objects, conventions).
- ERD: [Chen notation](docs/diagrams/ziad_belcadi_team11_chen.png) and [Crow's Foot notation](docs/diagrams/ziad_belcadi_team11_crow.png) (PlantUML sources next to them).

---

## 1. Features

| Area | What users can do | Requirements |
|---|---|---|
| Accounts | Sign in with an AUI email (student or faculty), register as a student, sign out; pages are restricted by role and ownership | FR-1 to FR-4 |
| Skill profile | Edit personal information; add, update and remove skills (level 1-5) and interests; browse the skill catalog and its hierarchy (`WITH RECURSIVE`) | FR-5 to FR-8 |
| Students | Search students by name, skill and minimum level; view public profiles; faculty endorse claimed skills | FR-9 to FR-11 |
| Projects | Create a project in one transaction (project, subtype, requirements, first team, Project Lead membership); edit it; browse/search/filter/sort; see the requirement fit on the detail page | FR-12 to FR-15 |
| Matching | Match score and qualification computed in SQL; **trigger-based match notifications**; recommended projects on the dashboard | FR-16 to FR-18 |
| Applications and teams | Apply, track and withdraw applications; the owner accepts applicants into a team or rejects them, creates teams and removes members | FR-19 to FR-22 |
| Notifications | Notification center (all or unread), mark as read, live unread badge | FR-23, FR-24 |
| Dashboards and reports | Student and faculty dashboards, landing page, Insights page with the 10 aggregation queries Q11-Q20 and their SQL | FR-25 to FR-28 |
| Installable app | Web app manifest, service worker, offline page, home-screen icons | NFR-7, NFR-8 |

## 2. Technology

- **PostgreSQL 18**: schema, constraints, a view (`notification_message`), 5 matching functions (SQL and PL/pgSQL), 10 triggers with their trigger functions, and 12 indexes.
- **Python 3.11 + Flask 3**: blueprints, server-rendered **Jinja2** templates.
- **psycopg 3** with **raw parameterized SQL** (`%s` placeholders). There is no ORM.
- Hand-written CSS and small vanilla JavaScript: no CDN, no build step, no external fonts.
- **PWA**: `manifest.webmanifest`, a service worker (`/sw.js`) and an offline page.
- **Desktop app**: `GoStartup.exe`, built with PyInstaller. It bundles Python, Flask, psycopg (with libpq) and the app, and shows GoStartup in a Microsoft Edge app-mode window (Edge is part of Windows 10/11).

```
 Browser / installed PWA (phone or desktop)
   |  HTML pages, forms (POST + CSRF token), small JSON API (unread badge)
   |  service worker: offline page, cached CSS/JS/icons
   v
 Flask app (app/__init__.py: create_app)
   blueprints: main | auth | students | notifications | api | skills
               projects | applications | insights | pwa
   app/security.py  sessions, role decorators, CSRF
   app/db.py        one psycopg connection per request, dict rows, transactions
   |  raw SQL with %s parameters
   v
 PostgreSQL 18
   tables (student, skill, student_skill, project, project_requirement, application,
           team, membership, notification, endorsement, ...)
   view       notification_message (builds the text of each notification)
   functions  project_match_score, student_qualifies, notify_matching_students,
              notify_student_matches, next_notif_no
   triggers   trg_requirement_match (deferred to COMMIT), trg_project_reopened,
              trg_student_skill_match, trg_application_guard/created/status/withdrawn,
              trg_membership_created/removed, trg_endorsement_created
```

## 3. Repository layout

```
gostartup/
  setup.cmd, setup.ps1    one-step setup of the source version on a new PC (section 4.2)
  build_exe.ps1           builds dist\GoStartup.exe (section 4.1)
  requirements-build.txt  build-only packages (PyInstaller, Pillow)
  desktop/                code of GoStartup.exe: launcher.py (server + window), firstrun.py (setup)
  packaging/              PyInstaller recipe (gostartup.spec)
  run.py                  development server (python run.py)
  config.py               settings read from .env
  requirements.txt        Flask, psycopg[binary], python-dotenv
  .env.example            template of the local settings file .env
  app/
    __init__.py           application factory, error pages, cache headers
    db.py                 database helpers (query_all, query_one, execute, transaction, ...)
    security.py           sign-in session, decorators, CSRF protection
    utils.py, filters.py  form parsing, pagination, Jinja filters
    insights_queries.py   aggregation queries Q11-Q20
    routes/               one blueprint per file (main, auth, students, notifications,
                          api, skills, projects, applications, insights, pwa)
    templates/            Jinja2 pages (base.html, _macros.html, offline.html, ...)
    static/               css/, js/ (app.js, projects.js, sw.js), img/, manifest.webmanifest
  database/
    ziad_belcadi_team_11_database_setup.sql        schema + sample data (creates the database)
    ziad_belcadi_team_11_aggregation_queries.sql   queries Q11-Q20
    team_11_triggers_and_functions.sql             matching functions, triggers, indexes
    team_11_trigger_demo.sql                       classroom demo (changes nothing)
  docs/                   REQUIREMENTS.md, DESIGN.md, CONTRACT.md, diagrams/
  tests/                  test suites (run_all.py runs all of them)
```

## 4. Setup (Windows PowerShell)

Requirements: Python 3.11 or newer (3.10 works), and PostgreSQL 18 (other recent versions
should work) with its default `postgres` user or any user allowed to create databases.

Every PC gets its **own** copy of the database with the same sample data, so the demo
accounts work everywhere. The app finds the database through its local settings file only,
and nothing in the code is tied to one computer.

| You want to... | Use |
|---|---|
| just run GoStartup | **4.1 `GoStartup.exe`**: one file, no Python needed |
| work on the code or run the tests | **4.2 `setup.cmd`** in a clone of the repository |
| control every step yourself | **4.3 manual setup** |

### 4.1 Desktop app: GoStartup.exe (easiest)

Get `GoStartup.exe` from the repository's **Releases** page, or build it yourself (below).
Then double-click it.

- **First start:** a short setup runs in the console window.
  - If PostgreSQL is not installed, it explains what it would install (PostgreSQL 18:
    about 400 MB, administrator rights, license) and installs it through winget **only if
    you agree**. You choose the password of the `postgres` account.
  - It asks for your PostgreSQL user and password, then creates the `gostartup`
    database with the sample data and triggers. It does not need `psql`.
  - If a `gostartup` database already exists, it keeps it. It asks before adding the
    triggers it needs, and it never deletes data unless you ask for `--reset-database`.
  - It saves the settings in `%APPDATA%\GoStartup\settings.env`.
- **Every start:** GoStartup opens in its own app window. **Closing that window stops
  GoStartup.** The console window shows the address and status.

| Command | Effect |
|---|---|
| `GoStartup.exe` | app window (Microsoft Edge app mode; Chrome if Edge is missing) |
| `GoStartup.exe --browser` | open in your normal web browser instead; press Enter in the console to quit |
| `GoStartup.exe --lan` | also let phones on the same Wi-Fi open it and install it (section 8) |
| `GoStartup.exe --setup` | run the first-time setup again (other PostgreSQL user, password or port) |
| `GoStartup.exe --reset-database` | re-create the database with fresh sample data (asks first) |
| `GoStartup.exe --port 5050` | first port to try (default 5000; it moves to the next free one) |

Python is not needed: it is inside the exe. Only the PostgreSQL server is needed, and the
setup installs it with your permission. The exe is not code-signed, so the first time
Windows SmartScreen may say "Windows protected your PC": click **More info → Run anyway**.

**Build it** (in a clone, after `setup.cmd` made `.venv`):

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

This writes `dist\GoStartup.exe` (about 14 MB). `build/` and `dist/` are not committed:
share the exe as a file or attach it to a GitHub Release. From the source code, the same
launcher runs with `.\.venv\Scripts\python.exe -m desktop.launcher` (it uses the repo's
`.env`).

### 4.2 Source version: one-step setup (for development)

```powershell
git clone https://github.com/GoStartup-devs/GoStartup-flask.git gostartup
cd gostartup
.\setup.cmd
```

You can also double-click `setup.cmd` in File Explorer. It runs `setup.ps1`, which:

1. checks for **Python 3.10+** and **PostgreSQL**. If one is missing, it lists exactly what it
   would install and asks **"Install them now? [y/N]"**:
   - Python 3.13: about 30 MB, for your Windows user only, no administrator rights;
   - PostgreSQL 18: about 400 MB, a Windows service, needs administrator approval. You
     choose its `postgres` password.

   Both come from their official publishers through winget, and installing them means you
   accept their licenses. Nothing is installed if you answer no; it shows the download links
   instead. `-CheckOnly` only reports what is installed.
2. creates `.venv` and installs `requirements.txt`;
3. asks for your PostgreSQL user (Enter = `postgres`) and password, and tests the connection;
4. creates the `gostartup` database from `database\ziad_belcadi_team_11_database_setup.sql`
   and installs `database\team_11_triggers_and_functions.sql`;
5. creates `gostartup_dev`, the copy used by the test suites;
6. writes your `.env` with a random `SECRET_KEY`, then checks that the app can connect.

It asks before it replaces an existing database or `.env`, so it is safe to run again.
After it prints "GoStartup is ready", start the app with
`.\.venv\Scripts\python.exe run.py`.

| Option | Effect |
|---|---|
| `-PgUser postgres` | PostgreSQL user (otherwise it asks) |
| `-PgHost`, `-PgPort` | another server, default `localhost` and `5432` |
| `-DbName name` | another database name (the test copy becomes `name_dev`) |
| `-Psql "C:\...\psql.exe"`, `-Python "C:\...\python.exe"` | programs that are not on the PATH |
| `-SkipPython`, `-SkipDatabase`, `-NoDevCopy` | skip a part |
| `-Force` | answer "yes" to re-creating the databases and `.env` (never installs programs) |
| `-InstallMissing` | install a missing Python/PostgreSQL without asking (for scripted setups) |
| `-CheckOnly` | only report whether Python and PostgreSQL are installed |

For example, from PowerShell: `powershell -ExecutionPolicy Bypass -File .\setup.ps1 -PgUser postgres`.
If `$env:PGPASSWORD` is already set, the script uses it instead of asking.

**One shared database for the whole team (optional).** Point `DB_HOST`, `DB_USER` and
`DB_PASSWORD` in everyone's `.env` at the same PostgreSQL server: a free hosted one, or one
teammate's PC on the same network (that PC must allow remote connections in
`postgresql.conf` / `pg_hba.conf`). Nothing in the code changes. Hosted services usually do
not allow `DROP DATABASE`, so there you load only the `CREATE TABLE`/`INSERT` part of the setup
script, then the triggers script.

### 4.3 Manual setup

```powershell
# 1. Python environment
cd gostartup
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Database
#    The setup script DROPS and re-creates the database "gostartup", then loads the sample
#    data (1,232 students, 320 projects, ...). Run it from the default "postgres" database.
psql -U postgres -v ON_ERROR_STOP=1 -f database\ziad_belcadi_team_11_database_setup.sql
#    Then install the matching functions, triggers and indexes (safe to re-run).
psql -U postgres -d gostartup -v ON_ERROR_STOP=1 -f database\team_11_triggers_and_functions.sql

# 3. Settings: copy the template and put your own PostgreSQL user and password in it
Copy-Item .env.example .env
notepad .env

# 4. Run
.\.venv\Scripts\python.exe run.py
# open http://127.0.0.1:5000
```

`.env` holds `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` and `SECRET_KEY`. It is
ignored by version control. Variables set in the shell override the file, for example
`$env:DB_NAME = "gostartup_dev"` to use a copy of the database.

Other ways to start the server:

| Command | Effect |
|---|---|
| `python run.py` | http://127.0.0.1:5000, this computer only, with the debugger |
| `python run.py --lan` | listens on all interfaces, so a phone on the same Wi-Fi can open `http://<computer-ip>:5000` (the IP is printed; the debugger is switched off) |
| `python run.py --lan --https` | HTTPS with a temporary self-signed certificate. This needs the optional package `cryptography` (`pip install cryptography`). Without it, the command prints how to install it and stops. |
| `python run.py --port 8000` | another port (also `HOST`, `PORT`, `HTTPS=1` environment variables) |

Windows may ask to allow Python through the firewall the first time you use `--lan`.

## 5. Demo accounts and walkthrough

There are no passwords in this prototype: you sign in with an existing AUI email. The sign-in
page also lists demo accounts that sign in with one click.

| Account | Email | Role in the demo |
|---|---|---|
| Student 168, Leo Silva | `leo.silva@aui.ma` | student with 7 skills and an endorsement |
| Student 821, Emiliano Ali | `emiliano.ali@aui.ma` | owner of project 3 "CarbonMate AI" |
| Faculty 1, Dr. Amara Okafor | `amara.okafor@aui.ma` | faculty member who endorses and sponsors |

A 5-minute walkthrough:
1. **Visitor**: open the landing page, then **Projects**, **Skills** (skill hierarchy) and **Insights** (queries Q11-Q20 with their SQL).
2. **Owner (821)**: click **New project**, add 2 required skills (for example Product Management, minimum 4, mandatory, and Go, minimum 3), and publish. The confirmation says how many matching students the database notified.
3. **Student (168)**: sign in from another browser (or a private window). The bell badge shows the new match notification. The project appears in the dashboard's **Recommended for you** and with **Only projects I qualify for** on the projects page. Open it to see the requirement fit, then **Apply**.
4. **Owner (821)**: the owner gets a "New application from Leo Silva" notification. Open **Manage**, accept Leo into a new team with a role.
5. **Student (168)**: the application notification now says "was accepted." and a team notification appears. **My applications** shows the team.
6. **Student (168)**: on **Profile**, add or raise a skill. When this makes new open projects match, the message says how many.
7. **Faculty (1)**: open **Students**, filter by skill and minimum level, open a profile and endorse a skill. The student receives an endorsement notification.

## 6. How the trigger-based matching works

Each requirement of a project is a skill with a minimum level and a mandatory flag. For a
student S and a project P:
- a requirement is **met** when S's proficiency in that skill is at least the minimum;
- the **match score** is the percentage of requirements met: `project_match_score(S, P)`;
- S **qualifies** when every mandatory requirement is met and at least one requirement is met: `student_qualifies(S, P)`.

The triggers:
- `trg_requirement_match` is a **constraint trigger on `project_requirement`, `DEFERRABLE INITIALLY DEFERRED`**. Creating a project inserts the project, its requirements, its team and the owner's membership in one transaction. The trigger waits for COMMIT, when all the requirements exist, and calls `notify_matching_students(P)`. That function inserts one `match` notification for every qualifying student, except the owner, members, applicants and students already notified about P.
- `trg_project_reopened` does the same when a project goes back to `open`.
- `trg_student_skill_match` calls `notify_student_matches(S)` when a student adds a skill or raises its level.
- The other triggers keep notifications consistent:
  - an application notifies the applicant and the owner;
  - a status change updates the applicant's notification;
  - a withdrawal or member removal deletes the stale notification;
  - a new member gets a "You joined team ..." notification;
  - an endorsement notifies the student.
- `trg_application_guard` rejects applications to closed projects, applications past the deadline, and applications by the owner or a member.

The text of a notification is not stored: the `notification_message` view builds it from the
current state of the project, application and team.

**Classroom demo** (runs inside `BEGIN ... ROLLBACK`, so the database is unchanged afterwards):

```powershell
psql -U postgres -d gostartup -v ON_ERROR_STOP=1 -f database\team_11_trigger_demo.sql
```

It shows a student profile, creates a project with requirements, fires the deferred trigger
(`SET CONSTRAINTS trg_requirement_match IMMEDIATE`), lists the generated match notifications
next to `student_qualifies()`, applies, accepts, raises a skill, and finally proves that
nothing was kept.

## 7. Tests

The suites use a **copy** of the database named `gostartup_dev`, never `gostartup`. Each suite
deletes the rows it creates.

```powershell
# one-time: create the copy (setup.ps1 already does this; no one must be connected to gostartup)
psql -U postgres -c "CREATE DATABASE gostartup_dev TEMPLATE gostartup"

$env:DB_NAME = "gostartup_dev"
.\.venv\Scripts\python.exe tests\run_all.py        # add -v to see every check
```

`run_all.py` runs the following suites and prints a summary:
- `check_routes`: URL map, templates, PWA files, SQL functions and triggers;
- `be1_all`: triggers, sign-in, profile, directory, notifications and skills;
- `be2_run_all`: projects, applications, dashboards and insights;
- `fe1_render` and `fe2_render`: every template rendered with sample data;
- `fe1_routes` and `fe2_routes`: the pages through the real routes.

At the end it checks that no test rows are left.

## 8. Installing on a phone (PWA)

1. On the PC, start GoStartup for the network: `GoStartup.exe --lan` (desktop app) or
   `python run.py --lan` (source version). Open the printed address on the phone (same Wi-Fi).
2. **Android (Chrome)**: menu ⋮ → **Add to Home screen** / **Install app**. When the browser offers it, the app menu also shows **Install the app**.
3. **iPhone (Safari)**: Share → **Add to Home Screen**.

GoStartup then opens full screen with its own icon and the purple status bar. If the
connection drops, an offline page is shown. CSS, JavaScript and icons are cached, but pages
of a signed-in user are never stored on the device.

**HTTPS caveat:** browsers enable the service worker (offline page, full installation) only on
`https://` sites or on `localhost`. Over plain `http://<computer-ip>` the phone can still add a
home-screen shortcut and use the app, but without the offline features.

`--https` uses a self-signed certificate, so the phone shows a warning that must be accepted.
Chrome may still refuse the service worker with such a certificate. For a full installation,
use a trusted certificate (for example one created with mkcert) or Chrome's USB port
forwarding (`chrome://inspect`, forward port 5000, then open `http://localhost:5000` on the
phone).

**Toward a store app.** The phone version needs a running GoStartup server, because the data
lives in PostgreSQL. Once GoStartup is hosted on a public HTTPS address, the same PWA can be
packaged for the stores without rewriting the interface:
- Android: a Trusted Web Activity, for example with Bubblewrap or PWABuilder;
- both platforms: a Capacitor shell, the option the original proposal mentioned.

## 9. Known limitations

- **No passwords:** anyone who knows an AUI email from the sample data can sign in as that user. The schema has no credential column. A real deployment would use the university's single sign-on.
- Faculty accounts cannot be created from the app; they come from the data.
- New keys are computed as `MAX(id) + 1`, which suits a single-user prototype but would need sequences under concurrent use.
- Projects have no creation date, so "newest" means the highest `project_id`. Notifications store a date only.
- Matching uses the exact skill only: the skill hierarchy (React under JavaScript) and endorsements are displayed but do not change the score.
- The development server (`run.py`) is not meant for production. Use a WSGI server and HTTPS for a real deployment.
- `GoStartup.exe` is Windows-only and not code-signed, so SmartScreen warns the first time. Each PC runs its own server and database; several people share data only through a shared database (section 4.2).
- The sample data was generated and then checked by the team (see the header of the setup script).
