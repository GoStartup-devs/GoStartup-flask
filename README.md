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
- [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md): numbered requirements FR-1...FR-30 and NFR-1...NFR-12, and the student skill profile schema.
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
| **Live updates** | When anything changes the database (another user, psql, pgAdmin), every open page that shows that data refreshes by itself within a second; the unread badge updates at once; a "Live" pill shows the connection | FR-29 |
| **Database section** | Add, edit, delete and search rows of every table from the browser, without signing in, on the computer that runs GoStartup (`/admin`, "Database" in the menu) | FR-30 |
| Installable app | Web app manifest, service worker, offline page, home-screen icons | NFR-7, NFR-8 |

## 2. Technology

- **PostgreSQL 18**: schema, constraints, a view (`notification_message`), 5 matching functions (SQL and PL/pgSQL), 26 triggers (10 for matching and notifications, 16 for live updates with `LISTEN`/`NOTIFY`) with their trigger functions, and 12 indexes.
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
   app/realtime.py  one LISTEN connection -> /api/events stream -> static/js/live.js
   |  raw SQL with %s parameters             ^ NOTIFY gostartup_changes
   v                                         |
 PostgreSQL 18
   tables (student, skill, student_skill, project, project_requirement, application,
           team, membership, notification, endorsement, ...)
   view       notification_message (builds the text of each notification)
   functions  project_match_score, student_qualifies, notify_matching_students,
              notify_student_matches, next_notif_no
   triggers   trg_requirement_match (deferred to COMMIT), trg_project_reopened,
              trg_student_skill_match, trg_application_guard/created/status/withdrawn,
              trg_membership_created/removed, trg_endorsement_created,
              trg_realtime_<table> (one per table: NOTIFY on every committed change)
```

## 3. Repository layout

```
gostartup/
  setup.cmd, setup.ps1    one-step setup of the source version on Windows (section 4.2)
  setup.sh                the same for macOS and Linux
  build_exe.ps1           builds dist\GoStartup.exe on Windows (section 4.1)
  build_app.sh            builds and packs the desktop app on macOS / Linux
  .github/workflows/      build.yml: builds and tests the desktop app on all systems
  requirements-build.txt  build-only packages (PyInstaller, Pillow)
  desktop/                code of GoStartup.exe: launcher.py (server + window), firstrun.py (setup)
  packaging/              PyInstaller recipe (gostartup.spec), macOS starter (GoStartup.command)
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

## 4. Setup (Windows, macOS, Linux)

Requirements: Python 3.10 or newer and PostgreSQL 14 or newer (the team uses Python 3.11 and
PostgreSQL 18), with a PostgreSQL user that is allowed to create databases. The setup tools
below check this and, with your permission, install what is missing.

Every computer gets its **own** copy of the database with the same sample data, so the demo
accounts work everywhere. The app finds the database through its local settings file only,
and nothing in the code is tied to one computer.

| You want to... | Windows | macOS / Linux |
|---|---|---|
| just run GoStartup (4.1) | `GoStartup.exe` | `GoStartup` (zip / tar.gz) |
| work on the code or run the tests (4.2) | `setup.cmd` | `./setup.sh` |
| control every step yourself (4.3) | manual setup | manual setup |

### 4.1 Desktop app (easiest): no Python needed

Download the file for your system from the repository's **Releases** page:

| System | File | How to start it |
|---|---|---|
| Windows 10/11 | `GoStartup.exe` | double-click it. The first time, SmartScreen may say "Windows protected your PC": click **More info → Run anyway**. |
| macOS, Apple Silicon (M1 or newer) | `GoStartup-macOS-AppleSilicon.zip` | unzip it and double-click **GoStartup.command**. The app is not signed by Apple, so the first time macOS blocks it: on macOS 14 or older, right-click → **Open** → **Open**; on macOS 15 or newer, try once, then **System Settings → Privacy & Security → Open Anyway**. |
| macOS, Intel | `GoStartup-macOS-Intel.zip` | the same as Apple Silicon |
| Linux (x64: Ubuntu 22.04+, Debian 12+, Fedora 36+, ...) | `GoStartup-Linux-x64.tar.gz` | `tar xzf GoStartup-Linux-x64.tar.gz`, then `./GoStartup/GoStartup` in a terminal |

- **First start:** a short setup runs in the console or terminal window.
  - If PostgreSQL is not installed, it explains what it would install and installs it
    **only if you agree**:
    - Windows: PostgreSQL 18 through winget (about 400 MB, administrator approval). You choose
      the password of the `postgres` account.
    - macOS: `postgresql@18` through Homebrew. Your Mac account becomes its administrator, with
      no password needed. Without Homebrew, it points you to Postgres.app.
    - Linux: your distribution's `postgresql` package through apt-get or dnf (sudo asks for your
      password). It then creates a PostgreSQL role named after your account, so you sign in
      through the local socket without a password.
  - It asks for your PostgreSQL user and password (on macOS/Linux the default is your account
    name with no password), then creates the `gostartup` database with the sample data and
    triggers. It does not need `psql`.
  - If a `gostartup` database already exists, it keeps it. It asks before adding the
    triggers it needs, and it never deletes data unless you ask for `--reset-database`.
  - It saves the settings in `%APPDATA%\GoStartup\settings.env` (Windows),
    `~/Library/Application Support/GoStartup/settings.env` (macOS) or
    `~/.config/gostartup/settings.env` (Linux).
- **Every start:** GoStartup opens in its own app window, using Edge, Chrome, Chromium or Brave
  in app mode. Without one of these, it opens in your normal browser. **Closing the window
  stops GoStartup** (on macOS, quit it with Cmd+Q).

| Option (`GoStartup.exe` on Windows, `./GoStartup` on macOS/Linux) | Effect |
|---|---|
| *(none)* | app window |
| `--browser` | open in your normal web browser instead; press Enter in the console to quit |
| `--lan` | also let phones on the same Wi-Fi open it and install it (section 8) |
| `--setup` | run the first-time setup again (other PostgreSQL user, password or port) |
| `--reset-database` | re-create the database with fresh sample data (asks first) |
| `--port 5050` | first port to try (default 5000; it moves to the next free one) |
| `--settings FILE` | use another settings file |

Python is not needed: it is inside the app. Only the PostgreSQL server is needed, and the
setup installs it with your permission.

**Build it yourself.** PyInstaller only builds for the system it runs on:

- Windows, in a clone after `setup.cmd`: `powershell -ExecutionPolicy Bypass -File .\build_exe.ps1`
  → `dist\GoStartup.exe`, about 14 MB.
- macOS or Linux, after `./setup.sh`: `./build_app.sh` → `dist/GoStartup` plus the shareable
  `dist/GoStartup-macOS-<chip>.zip` or `dist/GoStartup-Linux-x64.tar.gz`.
- All systems at once: the GitHub Actions workflow
  [`.github/workflows/build.yml`](.github/workflows/build.yml) builds on GitHub's Windows,
  Linux and macOS (Apple Silicon and Intel) machines. On each one it first runs the
  one-step setup and the 8 test suites on a fresh PostgreSQL, then builds the app and
  smoke-tests the result (`tests/smoke_desktop.py`: it creates the database, loads pages,
  signs in, and stops).
  - Start it from the **Actions** tab (**Run workflow**): the files appear as build
    artifacts.
  - Or **publish a release**: the four files are attached to it automatically.

`build/` and `dist/` are not committed. From the source code, the same launcher runs with
`python -m desktop.launcher`, using the repo's `.env`.

### 4.2 Source version: one-step setup (for development)

**macOS / Linux:**

```bash
git clone https://github.com/GoStartup-devs/GoStartup-flask.git gostartup
cd gostartup
./setup.sh
```

`setup.sh` follows the same steps as the Windows script below, and asks the same
**"Install them now? [y/N]"** question before it installs anything: Homebrew on macOS,
apt-get or dnf on Linux. On Linux it signs you in through the local socket with a role named
after your account, so no PostgreSQL password is needed. Its options are written in lowercase
with dashes: `--pg-user`, `--pg-host`, `--pg-port`, `--db-name`, `--force`, `--install-missing`,
`--check-only`, `--skip-python`, `--skip-database`, `--no-dev-copy` (`./setup.sh --help`).
Then start the app with `.venv/bin/python run.py`.

**Windows:**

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

### 6.1 Live updates (LISTEN / NOTIFY)

Every table has a statement-level trigger `trg_realtime_<table>`. Each committed `INSERT`,
`UPDATE`, `DELETE` or `TRUNCATE` sends a message on the channel `gostartup_changes`, for
example `{"table": "project", "op": "UPDATE"}`.
- NOTIFY is transactional: a rolled-back change sends nothing, and one statement that
  changes 1,000 rows sends one message.
- The app keeps one `LISTEN` connection (`app/realtime.py`) and streams the messages to every
  open page through Server-Sent Events (`GET /api/events`).
- `static/js/live.js` refreshes the page when a table it shows has changed, and refreshes the
  unread badge when `notification` changes.
- While you are typing in a form, it does not reload. It shows "This page changed in the
  database" with a **Refresh** button instead.

To try it, open a project page in GoStartup, then change it from psql or pgAdmin:

```sql
UPDATE project SET title = 'CarbonMate AI (renamed in psql)' WHERE project_id = 3;
```

The open page shows the new title about a second later, with the message "Updated live:
projects changed in the database". To watch the raw messages in psql, run
`LISTEN gostartup_changes;`, then any query. On several computers, the updates are shared
only through a shared database (section 4.2).

### 6.2 Database section: add, edit and delete from the browser

Open **Database** in the menu (`/admin`) to see every table and its row count. In it you can:
- open a table to search its rows (newest first);
- **add** a row, or **edit** or **delete** one.

The forms are built from PostgreSQL's own description of each table, read from the catalog
at every request:
- foreign keys become drop-down lists of names, for example `5 - Hira Ferreira`;
- `CHECK` lists become choices, for example status `open` / `in_progress` / `completed`;
- every rule is shown under its field;
- an integer key left empty gets the next free number. Composite keys count per scope:
  `notif_no` counts per student and `team_no` per project.

A column added with `ALTER TABLE` in psql appears in the forms at once, without
restarting or rebuilding.

Each change is a plain parameterized `INSERT`, `UPDATE` or `DELETE`, so all the constraints
and triggers apply. A refused change shows PostgreSQL's message next to the form, with your
input kept: a non-AUI email, proficiency 9, a duplicate key, or `trg_application_guard`.
Open pages update live.

The section needs no sign-in, so it opens **only on the computer that runs GoStartup**
(requests from `127.0.0.1` / `::1`). Phones and laptops that connect with `--lan` get
"403". Tested by `tests/admin_check.py`.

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

At the end it checks that no test rows are left. On macOS/Linux use `.venv/bin/python`
instead of `.venv\Scripts\python.exe`.

`tests/smoke_desktop.py` tests the desktop app: `python tests/smoke_desktop.py source`, or
give it the path of a built app. It uses a throwaway database `gostartup_smoke` and the
server named by `PGHOST`, `PGPORT`, `PGUSER` and `PGPASSWORD`.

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

### 8.1 Troubleshooting: a window shows "404 Page not found" or old data

The footer of every page, on the computer itself, shows **which GoStartup answers and which
database it uses**, for example `GoStartup 1.2.0 · database gostartup · 127.0.0.1:5000`.

A window opened from a **pinned taskbar icon**, an old shortcut or a browser bookmark does
**not** start GoStartup. It talks to whatever answers on that address, often an older copy
still running in the background. That older copy may use another database, where the account
the window is signed in as does not exist, so before 1.1.2 it showed "404".

- If nothing answers, the window now shows "GoStartup is not running": start the app first.
- At start, the desktop app looks for a GoStartup that is already running. It reuses one of
  the same version, and names any other copy (version and database) so it can be closed:
  its console window, or Task Manager > GoStartup.

## 9. Known limitations

- **No passwords:** anyone who knows an AUI email from the sample data can sign in as that user. The schema has no credential column. A real deployment would use the university's single sign-on.
- Faculty accounts cannot be created from the app; they come from the data.
- New keys are computed as `MAX(id) + 1`, which suits a single-user prototype but would need sequences under concurrent use.
- Projects have no creation date, so "newest" means the highest `project_id`. Notifications store a date only.
- Matching uses the exact skill only: the skill hierarchy (React under JavaScript) and endorsements are displayed but do not change the score.
- The development server (`run.py`) is not meant for production. Use a WSGI server and HTTPS for a real deployment.
- The desktop app is not code-signed, so Windows SmartScreen and macOS Gatekeeper warn the first time (section 4.1). The Linux build needs glibc 2.35 or newer and an x64 processor. Each PC runs its own server and database; several people share data only through a shared database (section 4.2).
- The sample data was generated and then checked by the team (see the header of the setup script).
