####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# First-run setup used by GoStartup.exe:                                           #
#   - finds the PostgreSQL server, and, only with the user's permission,          #
#     installs PostgreSQL 18 through winget when it is missing                     #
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
EXPECTED_TRIGGERS = 10

POSTGRES_PACKAGE = "PostgreSQL.PostgreSQL.18"
POSTGRES_URL = "https://www.postgresql.org/download/windows/"
PASSWORD_RULE = re.compile(r"^[A-Za-z0-9_.!@#+=-]{4,64}$")


# ---------------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------------

def resource_path(*parts):
    """Path of a file shipped with the program (inside GoStartup.exe, or the repo)."""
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


def port_open(host, port, timeout=1.0):
    """True when something accepts TCP connections on host:port."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def installed_postgres():
    """Folders of PostgreSQL versions installed in the default place, newest first."""
    root = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "PostgreSQL")
    found = glob.glob(os.path.join(root, "*", "bin", "pg_ctl.exe"))
    return sorted((os.path.dirname(os.path.dirname(p)) for p in found),
                  key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 0), reverse=True)


def connect_kwargs(settings, dbname=None):
    return dict(host=settings["DB_HOST"], port=int(settings["DB_PORT"]),
                user=settings["DB_USER"], password=settings["DB_PASSWORD"],
                dbname=dbname or settings["DB_NAME"], connect_timeout=5)


def short_error(error):
    """First line of a psycopg error, without the long connection details."""
    text = str(error).strip().splitlines()
    return text[-1] if text else error.__class__.__name__


# ---------------------------------------------------------------------------------
# Settings file (same format as the .env of the source version)
# ---------------------------------------------------------------------------------

def write_settings(path, settings):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    password = settings["DB_PASSWORD"].replace("\\", "\\\\").replace('"', '\\"')
    lines = [
        "# GoStartup settings, written by the first-run setup of GoStartup.exe.",
        "# Run 'GoStartup.exe --setup' to change them.",
        "DB_HOST=%s" % settings["DB_HOST"],
        "DB_PORT=%s" % settings["DB_PORT"],
        "DB_NAME=%s" % settings["DB_NAME"],
        "DB_USER=%s" % settings["DB_USER"],
        'DB_PASSWORD="%s"' % password,
        "SECRET_KEY=%s" % settings.get("SECRET_KEY", secrets.token_hex(32)),
    ]
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")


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


def offer_postgres_install(port):
    """Explain what would be installed and, only if the user agrees, install it.
    Returns (port, password) of the new server, or None."""
    winget = shutil.which("winget")
    say()
    say("GoStartup needs a PostgreSQL database server, which is not installed on this PC.")
    say("Everything else (Python, Flask, the app) is already inside GoStartup.exe.")
    say()
    say("It can install for you:")
    say("  PostgreSQL 18 database server (%s)" % POSTGRES_PACKAGE)
    say("    about 400 MB download and 1 GB on disk, installed for all users as a Windows")
    say("    service that starts with Windows, listening on port %d (this PC only)," % port)
    say("    with the psql command line tools and pgAdmin. License: PostgreSQL License.")
    say("    Needs administrator rights: Windows will show a User Account Control prompt.")
    say("    You will choose the password of its 'postgres' administrator account.")
    say("It is downloaded from its official publisher through winget, the Windows Package")
    say("Manager. Installing it means you accept its license terms.")
    say()
    if not winget:
        say("winget (the Windows Package Manager) is not available on this PC, so please")
        say("install PostgreSQL by hand from %s" % POSTGRES_URL)
        say("(remember the password you choose), then start GoStartup again.")
        return None
    if not ask_yes_no("Install PostgreSQL 18 now?"):
        say("Nothing was installed. You can install it by hand from %s" % POSTGRES_URL)
        return None
    password = choose_new_password()
    if not password:
        say("No valid password was chosen; nothing was installed.")
        return None
    say()
    say("Installing PostgreSQL 18. This can take several minutes; approve the Windows")
    say("administrator prompt when it appears...")
    override = ("--mode unattended --unattendedmodeui minimal --superpassword %s "
                "--serverport %d --disable-components stackbuilder" % (password, port))
    result = subprocess.run([winget, "install", "--id", POSTGRES_PACKAGE, "--exact",
                             "--source", "winget", "--silent",
                             "--accept-package-agreements", "--accept-source-agreements",
                             "--disable-interactivity", "--override", override])
    if result.returncode != 0:
        say("winget could not install PostgreSQL (exit code %s). If you declined the" % result.returncode)
        say("administrator prompt, start GoStartup again; otherwise install it by hand from")
        say(POSTGRES_URL)
        return None
    say("Waiting for the new server to start...")
    for _ in range(60):
        if port_open("localhost", port):
            say("PostgreSQL is installed and running on port %d." % port)
            return port, password
        time.sleep(2)
    say("PostgreSQL was installed but is not answering yet. Restart the PC, then start GoStartup again.")
    return None


def find_server():
    """Returns (host, port, new_password_or_None), or None when setup cannot go on."""
    host = "localhost"
    if port_open(host, 5432):
        return host, 5432, None
    folders = installed_postgres()
    if not folders:
        port = 5432
        while port_open("127.0.0.1", port, 0.3) and port < 5442:
            port += 1
        installed = offer_postgres_install(port)
        if not installed:
            return None
        return host, installed[0], installed[1]
    # Installed, but nothing answers on 5432: stopped service or another port
    say("PostgreSQL is installed (%s) but does not answer on port 5432." % folders[0])
    say("If it is stopped: press the Windows key, open 'Services', find 'postgresql-x64-NN'")
    say("and click Start. If it uses another port, type that port below.")
    for _ in range(3):
        port = ask("PostgreSQL port", "5432")
        if port.isdigit() and port_open(host, int(port)):
            return host, int(port), None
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
            say("The '%s' database does not have GoStartup's matching functions and" % settings["DB_NAME"])
            say("triggers yet. Installing them adds functions, triggers and indexes;")
            say("it does not change the data already in the database.")
            if not ask_yes_no("Install them now?"):
                say("GoStartup needs them to run (they compute matches and notifications).")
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

def run_wizard(settings_path, current=None, reset=False):
    """Interactive first-run setup. Returns the saved settings, or None."""
    current = current or {}
    print()
    print("=" * 78)
    print("  GoStartup - first-time setup")
    print("=" * 78)
    say("GoStartup keeps its data in a PostgreSQL database on this PC.")
    say("This setup finds (or, with your permission, installs) PostgreSQL, creates the")
    say("'gostartup' database with the team's sample data, and saves the settings in")
    say(settings_path)
    say()

    server = find_server()
    if not server:
        return None
    host, port, new_password = server
    settings = {"DB_HOST": host, "DB_PORT": str(port), "DB_NAME": current.get("DB_NAME", DB_NAME),
                "SECRET_KEY": current.get("SECRET_KEY") or secrets.token_hex(32)}

    if new_password:
        settings["DB_USER"], settings["DB_PASSWORD"] = "postgres", new_password
    else:
        say("PostgreSQL answers on %s:%d." % (host, port))
        for attempt in range(3):
            settings["DB_USER"] = ask("PostgreSQL user name", current.get("DB_USER") or "postgres")
            settings["DB_PASSWORD"] = getpass.getpass("  Password for '%s': " % settings["DB_USER"])
            try:
                with psycopg.connect(**connect_kwargs(settings, "postgres")) as conn:
                    allowed = conn.execute("SELECT rolcreatedb OR rolsuper FROM pg_roles "
                                           "WHERE rolname = current_user").fetchone()[0]
                if not allowed:
                    say("This user may not create databases; use 'postgres' instead.")
                    continue
                break
            except psycopg.OperationalError as e:
                say("Could not sign in: %s" % short_error(e))
        else:
            say("Setup stopped: no working PostgreSQL user and password.")
            return None

    say()
    if not prepare_database(settings, reset=reset):
        return None
    write_settings(settings_path, settings)
    say("Settings saved.")
    return settings
