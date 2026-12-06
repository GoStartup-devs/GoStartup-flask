####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# First-run setup used by the GoStartup desktop app (Windows, macOS, Linux):       #
#   - finds the PostgreSQL server, and, only with the user's permission,          #
#     installs it when it is missing (winget / Homebrew / apt or dnf)              #
#   - asks for the PostgreSQL user and password and tests them                     #
#   - creates the gostartup database (sample data + triggers) with psycopg,        #
#     so psql is not needed                                                        #
#   - saves the settings file read at every start                                  #
#                                                                                  #
# Team 11, last updated: Dec 6, 2026                                               #
####################################################################################

import getpass
import glob
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time

import psycopg
from psycopg import sql

DB_NAME = "gostartup"
SETUP_SQL = "ziad_belcadi_team_11_database_setup.sql"
TRIGGERS_SQL = "team_11_triggers_and_functions.sql"
EXPECTED_TRIGGERS = 26    # 10 matching/notification triggers + 16 real-time (LISTEN/NOTIFY)

if sys.platform.startswith("win"):
    PLATFORM = "windows"
elif sys.platform == "darwin":
    PLATFORM = "macos"
else:
    PLATFORM = "linux"

WINGET_PACKAGE = "PostgreSQL.PostgreSQL.18"
BREW_FORMULA = "postgresql@18"
POSTGRES_URL = {
    "windows": "https://www.postgresql.org/download/windows/",
    "macos": "https://postgresapp.com/  (or https://www.postgresql.org/download/macosx/)",
    "linux": "https://www.postgresql.org/download/linux/",
}[PLATFORM]
PASSWORD_RULE = re.compile(r"^[A-Za-z0-9_.!@#+=-]{4,64}$")
LINUX_SOCKET_DIRS = ("/var/run/postgresql", "/run/postgresql", "/tmp")


# ---------------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------------

def resource_path(*parts):
    """Path of a file shipped with the program (inside the app, or the repo)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, *parts)


def say(text=""):
    print("  " + text if text else "")


def ask(prompt, default=""):
    suffix = " [%s]" % default if default else ""
    answer = input("  %s%s: " % (prompt, suffix)).strip()
    return answer or default


def ask_yes_no(prompt):
    return input("  %s [y/N]: " % prompt).strip().lower() in ("y", "yes")


def os_user():
    return getpass.getuser()


def default_db_user():
    """Windows installers create 'postgres' with a password; Homebrew, Postgres.app and
    GoStartup's Linux setup use a role named after the computer account instead."""
    return "postgres" if PLATFORM == "windows" else os_user()


def port_open(host, port, timeout=1.0):
    """True when something accepts TCP connections on host:port."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def linux_socket_dir(port=5432):
    """Directory of the local PostgreSQL socket on Linux (used for password-free sign-in)."""
    for folder in LINUX_SOCKET_DIRS:
        if os.path.exists(os.path.join(folder, ".s.PGSQL.%d" % int(port))):
            return folder
    return None


def server_reachable(host, port):
    if host.startswith("/"):
        return os.path.exists(os.path.join(host, ".s.PGSQL.%d" % int(port)))
    return port_open(host, port, timeout=2)


def run(command):
    """Run an installer command in this terminal (the user can see and answer it)."""
    say("$ " + " ".join(command))
    return subprocess.run(command).returncode


def installed_postgres():
    """Places where a PostgreSQL server seems to be installed, newest first."""
    if PLATFORM == "windows":
        root = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "PostgreSQL")
        patterns = [os.path.join(root, "*", "bin", "pg_ctl.exe")]
    elif PLATFORM == "macos":
        patterns = ["/opt/homebrew/opt/postgresql*/bin/pg_ctl", "/usr/local/opt/postgresql*/bin/pg_ctl",
                    "/Applications/Postgres.app/Contents/Versions/*/bin/pg_ctl"]
    else:
        patterns = ["/usr/lib/postgresql/*/bin/pg_ctl", "/usr/pgsql-*/bin/pg_ctl", "/usr/bin/pg_ctl"]
    found = []
    for pattern in patterns:
        found += glob.glob(pattern)
    if not found and shutil.which("pg_ctl"):
        found.append(shutil.which("pg_ctl"))
    return sorted(set(found), reverse=True)


def start_hint():
    if PLATFORM == "windows":
        return ["If it is stopped: press the Windows key, open 'Services', find",
                "'postgresql-x64-NN' and click Start."]
    if PLATFORM == "macos":
        return ["If it is stopped: run 'brew services start %s' in Terminal," % BREW_FORMULA,
                "or open Postgres.app and click Start."]
    return ["If it is stopped: run 'sudo systemctl start postgresql' in a terminal."]


def connect_kwargs(settings, dbname=None):
    return dict(host=settings["DB_HOST"], port=int(settings["DB_PORT"]),
                user=settings["DB_USER"], password=settings.get("DB_PASSWORD", ""),
                dbname=dbname or settings["DB_NAME"], connect_timeout=5)


def short_error(error):
    """Last line of a psycopg error, without the long connection details."""
    text = str(error).strip().splitlines()
    return text[-1] if text else error.__class__.__name__


# ---------------------------------------------------------------------------------
# Settings file (same format as the .env of the source version)
# ---------------------------------------------------------------------------------

def write_settings(path, settings):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    password = settings.get("DB_PASSWORD", "").replace("\\", "\\\\").replace('"', '\\"')
    lines = [
        "# GoStartup settings, written by the first-run setup of the GoStartup desktop app.",
        "# Start GoStartup with --setup to change them.",
        "DB_HOST=%s" % settings["DB_HOST"],
        "DB_PORT=%s" % settings["DB_PORT"],
        "DB_NAME=%s" % settings["DB_NAME"],
        "DB_USER=%s" % settings["DB_USER"],
        'DB_PASSWORD="%s"' % password,
        "SECRET_KEY=%s" % settings.get("SECRET_KEY", secrets.token_hex(32)),
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if PLATFORM != "windows":
        os.chmod(path, 0o600)   # the file holds a password: owner only


# ---------------------------------------------------------------------------------
# PostgreSQL server: find it, or install it with permission
# ---------------------------------------------------------------------------------

def choose_new_password():
    say("Choose a password for the PostgreSQL administrator account 'postgres'.")
    say("Write it down: you need it for pgAdmin, and GoStartup saves it in its settings.")
    say("Use 4-64 characters: letters, digits and  _ . - ! @ # + =  (no spaces or quotes).")
    for _ in range(3):
        first = getpass.getpass("  New 'postgres' password: ")
        second = getpass.getpass("  Type it again: ")
        if first != second:
            say("The two passwords are different. Try again.")
        elif not PASSWORD_RULE.match(first):
            say("That password uses characters that are not allowed. Try again.")
        else:
            return first
    return None


def create_linux_role(user):
    """Create a PostgreSQL role named after the Linux account (sign-in without password)."""
    say("GoStartup can create the PostgreSQL role '%s' (allowed to create databases)." % user)
    say("Linux then signs you in through the local socket, so no password is needed.")
    say("This uses sudo, so you may be asked for your Linux password.")
    if not ask_yes_no("Create the role now?"):
        return False
    return run(["sudo", "-u", "postgres", "createuser", "--createdb", user]) == 0


def wait_until_ready(check, seconds=120):
    for _ in range(seconds // 2):
        if check():
            return True
        time.sleep(2)
    return False


def describe_install(port, manager):
    say()
    say("GoStartup needs a PostgreSQL database server, which is not installed on this computer.")
    say("Everything else (Python, Flask, the app) is already inside the GoStartup app.")
    say()
    say("It can install for you:")
    if PLATFORM == "windows":
        say("  PostgreSQL 18 database server (winget package %s)" % WINGET_PACKAGE)
        say("    about 400 MB download and 1 GB on disk, installed for all users as a Windows")
        say("    service that starts with Windows, listening on port %d (this PC only)," % port)
        say("    with the psql command line tools and pgAdmin. License: PostgreSQL License.")
        say("    Needs administrator rights: Windows will show a User Account Control prompt.")
        say("    You will choose the password of its 'postgres' administrator account.")
        say("It is downloaded from its official publisher through winget, the Windows Package")
        say("Manager. Installing it means you accept its license terms.")
    elif PLATFORM == "macos":
        say("  PostgreSQL 18 database server (Homebrew formula %s)" % BREW_FORMULA)
        say("    about 30 MB download, installed in Homebrew's folder and started as a")
        say("    background service ('brew services') that listens on localhost:5432 only.")
        say("    Your macOS account '%s' becomes its administrator; no password is needed" % os_user())
        say("    on this Mac. License: PostgreSQL License.")
        say("It is installed with Homebrew. Installing it means you accept its license terms.")
    else:
        package = "postgresql" if manager == "apt-get" else "postgresql-server"
        say("  PostgreSQL database server (your distribution's '%s' package, via %s)" % (package, manager))
        say("    about 50 MB, installed for the whole system and started as a system service")
        say("    that listens on this computer only. License: PostgreSQL License.")
        say("    Needs administrator rights: sudo will ask for your Linux password.")
        say("    Then a PostgreSQL role named '%s' is created, so you sign in without a" % os_user())
        say("    password through the local socket.")
        say("Installing it means you accept its license terms.")
    say()


def offer_postgres_install(port):
    """Explain what would be installed and, only if the user agrees, install it.
    Returns (host, port, user, password) for the new server, or None."""
    if PLATFORM == "windows":
        manager = shutil.which("winget")
    elif PLATFORM == "macos":
        manager = shutil.which("brew")
    else:
        manager = "apt-get" if shutil.which("apt-get") else ("dnf" if shutil.which("dnf") else None)
    describe_install(port, manager)

    if not manager:
        tool = {"windows": "winget (the Windows Package Manager)", "macos": "Homebrew (https://brew.sh)",
                "linux": "apt-get or dnf"}[PLATFORM]
        say("%s is not available, so please install PostgreSQL by hand:" % tool)
        say(POSTGRES_URL)
        say("then start GoStartup again.")
        return None
    if not ask_yes_no("Install PostgreSQL now?"):
        say("Nothing was installed. You can install it by hand: %s" % POSTGRES_URL)
        return None

    if PLATFORM == "windows":
        password = choose_new_password()
        if not password:
            say("No valid password was chosen; nothing was installed.")
            return None
        say()
        say("Installing PostgreSQL 18. This can take several minutes; approve the Windows")
        say("administrator prompt when it appears...")
        override = ("--mode unattended --unattendedmodeui minimal --superpassword %s "
                    "--serverport %d --disable-components stackbuilder" % (password, port))
        code = subprocess.run([manager, "install", "--id", WINGET_PACKAGE, "--exact", "--source", "winget",
                               "--silent", "--accept-package-agreements", "--accept-source-agreements",
                               "--disable-interactivity", "--override", override]).returncode
        if code != 0:
            say("winget could not install PostgreSQL (exit code %s). If you declined the" % code)
            say("administrator prompt, start GoStartup again; otherwise install it by hand.")
            return None
        if not wait_until_ready(lambda: port_open("localhost", port)):
            say("PostgreSQL was installed but is not answering yet. Restart the PC and start GoStartup again.")
            return None
        return "localhost", port, "postgres", password

    if PLATFORM == "macos":
        if run([manager, "install", BREW_FORMULA]) != 0 or run([manager, "services", "start", BREW_FORMULA]) != 0:
            say("Homebrew could not install or start PostgreSQL. Install Postgres.app instead:")
            say(POSTGRES_URL)
            return None
        if not wait_until_ready(lambda: port_open("localhost", 5432)):
            say("PostgreSQL was installed but is not answering yet. Start GoStartup again in a minute.")
            return None
        return "localhost", 5432, os_user(), ""

    # Linux
    if manager == "apt-get":
        steps = [["sudo", "apt-get", "update"], ["sudo", "apt-get", "install", "-y", "postgresql"]]
    else:
        steps = [["sudo", "dnf", "install", "-y", "postgresql-server", "postgresql"],
                 ["sudo", "postgresql-setup", "--initdb"],
                 ["sudo", "systemctl", "enable", "--now", "postgresql"]]
    for step in steps:
        if run(step) != 0:
            say("The installation stopped (see the messages above). Install PostgreSQL by hand:")
            say(POSTGRES_URL)
            return None
    if not wait_until_ready(lambda: linux_socket_dir() is not None):
        say("PostgreSQL was installed but is not answering. Try 'sudo systemctl start postgresql'.")
        return None
    user = os_user()
    if run(["sudo", "-u", "postgres", "createuser", "--createdb", user]) != 0:
        say("Could not create the PostgreSQL role '%s' (maybe it already exists)." % user)
    return linux_socket_dir(), 5432, user, ""


def find_server():
    """Returns (host, port, user, password) where user/password are known only for a
    server installed just now, or None when setup cannot go on."""
    if port_open("localhost", 5432):
        if PLATFORM == "linux" and linux_socket_dir():
            return linux_socket_dir(), 5432, None, None
        return "localhost", 5432, None, None
    if PLATFORM == "linux" and linux_socket_dir():
        return linux_socket_dir(), 5432, None, None
    places = installed_postgres()
    if not places:
        port = 5432
        while port_open("127.0.0.1", port, 0.3) and port < 5442:
            port += 1
        return offer_postgres_install(port)
    # Installed, but nothing answers on 5432: stopped service or another port
    say("PostgreSQL is installed (%s) but does not answer on port 5432." % places[0])
    for line in start_hint():
        say(line)
    say("If it uses another port, type that port below.")
    for _ in range(3):
        port = ask("PostgreSQL port", "5432")
        if port.isdigit() and port_open("localhost", int(port)):
            return "localhost", int(port), None, None
        say("Nothing answers on port %s yet." % port)
    return None


# ---------------------------------------------------------------------------------
# Database: create it, load the sample data and install the triggers
# ---------------------------------------------------------------------------------

def database_exists(settings):
    with psycopg.connect(**connect_kwargs(settings, "postgres"), autocommit=True) as conn:
        row = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s",
                           (settings["DB_NAME"],)).fetchone()
    return row is not None


def trigger_count(settings):
    with psycopg.connect(**connect_kwargs(settings)) as conn:
        return conn.execute("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal").fetchone()[0]


def install_triggers(settings):
    with open(resource_path("database", TRIGGERS_SQL), encoding="utf-8") as f:
        script = f.read()
    # The file has its own BEGIN ... COMMIT, so the connection runs in autocommit mode
    with psycopg.connect(**connect_kwargs(settings), autocommit=True) as conn:
        conn.execute(script)


def create_database(settings, replace=False):
    """(Re)create the database from the team's setup script, then install the triggers."""
    name = settings["DB_NAME"]
    with psycopg.connect(**connect_kwargs(settings, "postgres"), autocommit=True) as conn:
        if replace:
            try:   # PostgreSQL 13+: also closes other sessions on the database
                conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
            except psycopg.errors.SyntaxError:
                conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))

    # The setup script is written for psql: everything after its "\c gostartup" line
    # is plain SQL (tables, view and INSERTs), sent here in one round trip.
    with open(resource_path("database", SETUP_SQL), encoding="utf-8") as f:
        text = f.read()
    marker = re.search(r"^\\c\s+gostartup\s*$", text, re.MULTILINE)
    body = text[marker.end():] if marker else text
    with psycopg.connect(**connect_kwargs(settings), autocommit=True) as conn:
        conn.execute(body)
    install_triggers(settings)


def prepare_database(settings, reset=False):
    """Make sure the database exists and has the triggers. Returns True when ready."""
    try:
        exists = database_exists(settings)
        if exists and reset:
            say("Re-creating '%s' DELETES everything in it and reloads the sample data." % settings["DB_NAME"])
            if not ask_yes_no("Re-create it?"):
                say("Keeping the existing database.")
                reset = False
        if not exists or reset:
            say("Creating the '%s' database and loading the sample data" % settings["DB_NAME"])
            say("(about 33,000 rows, takes a few seconds)...")
            create_database(settings, replace=exists)
            with psycopg.connect(**connect_kwargs(settings)) as conn:
                students = conn.execute("SELECT count(*) FROM student").fetchone()[0]
            say("Database ready: %d students, %d triggers." % (students, trigger_count(settings)))
        elif trigger_count(settings) < EXPECTED_TRIGGERS:
            say("The '%s' database is missing some of GoStartup's functions and triggers" % settings["DB_NAME"])
            say("(matching notifications and live updates). Installing them adds functions,")
            say("triggers and indexes; it does not change the data already in the database.")
            if not ask_yes_no("Install them now?"):
                say("GoStartup needs them to run (they compute matches, notifications and live updates).")
                return False
            install_triggers(settings)
            say("Installed: %d triggers." % trigger_count(settings))
        return True
    except psycopg.Error as e:
        say("Database problem: %s" % short_error(e))
        return False


# ---------------------------------------------------------------------------------
# The wizard
# ---------------------------------------------------------------------------------

def sign_in(settings, current):
    """Ask for the PostgreSQL user and password until they work. Returns True on success."""
    default_user = current.get("DB_USER") or default_db_user()
    for _ in range(3):
        settings["DB_USER"] = ask("PostgreSQL user name", default_user)
        hint = "" if PLATFORM == "windows" else " (press Enter if none)"
        settings["DB_PASSWORD"] = getpass.getpass("  Password for '%s'%s: " % (settings["DB_USER"], hint))
        try:
            with psycopg.connect(**connect_kwargs(settings, "postgres")) as conn:
                allowed = conn.execute("SELECT rolcreatedb OR rolsuper FROM pg_roles "
                                       "WHERE rolname = current_user").fetchone()[0]
            if allowed:
                return True
            say("This user may not create databases; use another one (for example 'postgres').")
        except psycopg.OperationalError as e:
            message = short_error(e)
            say("Could not sign in: %s" % message)
            missing_role = 'role "%s" does not exist' % settings["DB_USER"] in str(e)
            if PLATFORM == "linux" and missing_role and settings["DB_USER"] == os_user():
                if create_linux_role(os_user()):
                    continue
    return False


def run_wizard(settings_path, current=None, reset=False):
    """Interactive first-run setup. Returns the saved settings, or None."""
    current = current or {}
    print()
    print("=" * 78)
    print("  GoStartup - first-time setup")
    print("=" * 78)
    say("GoStartup keeps its data in a PostgreSQL database on this computer.")
    say("This setup finds (or, with your permission, installs) PostgreSQL, creates the")
    say("'gostartup' database with the team's sample data, and saves the settings in")
    say(settings_path)
    say()

    server = find_server()
    if not server:
        return None
    host, port, new_user, new_password = server
    settings = {"DB_HOST": host, "DB_PORT": str(port), "DB_NAME": current.get("DB_NAME", DB_NAME),
                "SECRET_KEY": current.get("SECRET_KEY") or secrets.token_hex(32)}

    if new_user is not None:
        settings["DB_USER"], settings["DB_PASSWORD"] = new_user, new_password
    else:
        where = "the local socket %s" % host if host.startswith("/") else "%s:%d" % (host, port)
        say("PostgreSQL answers on %s." % where)
        if not sign_in(settings, current):
            say("Setup stopped: no working PostgreSQL user and password.")
            return None

    say()
    if not prepare_database(settings, reset=reset):
        return None
    write_settings(settings_path, settings)
    say("Settings saved.")
    return settings
