#!/usr/bin/env bash
####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# One-step setup of GoStartup on macOS or Linux (setup.ps1 is the Windows one).    #
#   1. Requirements: Python 3.10+ and PostgreSQL. If they are missing, the script  #
#      explains what it would install and asks for permission first               #
#      (Homebrew on macOS, apt-get or dnf on Linux).                               #
#   2. Python virtual environment (.venv) + packages from requirements.txt         #
#   3. Connection test to the PostgreSQL server                                    #
#   4. Database "gostartup" (sample data) + matching functions and triggers        #
#   5. Copy "gostartup_dev" used by the test suites                                #
#   6. Local settings file .env                                                    #
#                                                                                  #
# Team 11, last updated: Dec 6, 2026                                               #
# Usage: ./setup.sh [options]          (./setup.sh --help lists them)              #
####################################################################################
# Written for bash 3.2, the version macOS ships.

set -u
cd "$(dirname "$0")" || exit 1
ROOT="$(pwd)"

PG_HOST=""
PG_PORT=5432
PG_USER=""
DB_NAME="gostartup"
PYTHON_CMD=""
PSQL_CMD=""
SKIP_PYTHON=0
SKIP_DATABASE=0
NO_DEV_COPY=0
FORCE=0
INSTALL_MISSING=0
CHECK_ONLY=0
TOTAL=6

usage() {
    cat <<'EOF'
Usage: ./setup.sh [options]
  --pg-host HOST      PostgreSQL host (default: the local socket on Linux, else localhost)
  --pg-port PORT      PostgreSQL port (default 5432)
  --pg-user USER      PostgreSQL user (otherwise it asks; default: your account name)
  --db-name NAME      database name (default gostartup; the test copy is NAME_dev)
  --python CMD        Python to use;  --psql PATH   psql to use
  --skip-python       do not create .venv
  --skip-database     do not create the databases
  --no-dev-copy       do not create the test copy
  --force             answer "yes" to re-creating the databases and .env (never installs programs)
  --install-missing   install a missing Python/PostgreSQL without asking (scripted setups)
  --check-only        only report whether Python and PostgreSQL are installed
The password comes from $PGPASSWORD when it is set; otherwise setup asks for it.
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --pg-host) PG_HOST="${2:-}"; shift 2 ;;
        --pg-port) PG_PORT="${2:-}"; shift 2 ;;
        --pg-user) PG_USER="${2:-}"; shift 2 ;;
        --db-name) DB_NAME="${2:-}"; shift 2 ;;
        --python) PYTHON_CMD="${2:-}"; shift 2 ;;
        --psql) PSQL_CMD="${2:-}"; shift 2 ;;
        --skip-python) SKIP_PYTHON=1; shift ;;
        --skip-database) SKIP_DATABASE=1; shift ;;
        --no-dev-copy) NO_DEV_COPY=1; shift ;;
        --force) FORCE=1; shift ;;
        --install-missing) INSTALL_MISSING=1; shift ;;
        --check-only) CHECK_ONLY=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1"; usage; exit 1 ;;
    esac
done

# ---------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------

if [ -t 1 ]; then
    C_STEP=$'\033[35m'; C_OK=$'\033[32m'; C_WARN=$'\033[33m'; C_ERR=$'\033[31m'; C_HI=$'\033[36m'; C_END=$'\033[0m'
else
    C_STEP=""; C_OK=""; C_WARN=""; C_ERR=""; C_HI=""; C_END=""
fi
PASSWORD_WAS_SET=0

step() { echo; echo "${C_STEP}[$1/$TOTAL] $2${C_END}"; }
ok()   { echo "${C_OK}      OK   $1${C_END}"; }
info() { echo "      $1"; }
warn() { echo "${C_WARN}      NOTE $1${C_END}"; }
miss() { echo "${C_WARN}      MISSING $1${C_END}"; }

stop_setup() {
    echo
    echo "${C_ERR}SETUP STOPPED: $1${C_END}"
    [ "$PASSWORD_WAS_SET" = 1 ] && unset PGPASSWORD
    exit 1
}

confirm() {   # confirm "question"  -> 0 for yes
    [ "$FORCE" = 1 ] && return 0
    local answer
    read -r -p "      $1 [y/N] " answer || answer=""
    case "$answer" in y|Y|yes|YES|Yes) return 0 ;; *) return 1 ;; esac
}

OS="$(uname -s)"
case "$OS" in
    Darwin) PLATFORM="macos" ;;
    Linux) PLATFORM="linux" ;;
    *) echo "This script is for macOS and Linux. On Windows, run setup.cmd."; exit 1 ;;
esac
OS_USER="$(id -un)"
PY_URL="https://www.python.org/downloads/"
if [ "$PLATFORM" = "macos" ]; then
    PG_URL="https://postgresapp.com/  (or https://www.postgresql.org/download/macosx/)"
else
    PG_URL="https://www.postgresql.org/download/linux/"
fi

find_python() {   # prints a Python 3.10+ command, or nothing
    local c
    for c in $PYTHON_CMD python3 python3.14 python3.13 python3.12 python3.11 python3.10 python; do
        command -v "$c" >/dev/null 2>&1 || continue
        if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
            echo "$c"; return
        fi
    done
}

python_has_venv() { "$1" -c 'import venv, ensurepip' >/dev/null 2>&1; }

find_psql() {   # prints the path of psql, or nothing
    local found="" p
    if [ -n "$PSQL_CMD" ]; then
        [ -x "$PSQL_CMD" ] && echo "$PSQL_CMD"; return
    fi
    if command -v psql >/dev/null 2>&1; then command -v psql; return; fi
    for p in /opt/homebrew/opt/postgresql@*/bin/psql /usr/local/opt/postgresql@*/bin/psql \
             /Applications/Postgres.app/Contents/Versions/latest/bin/psql \
             /usr/lib/postgresql/*/bin/psql /usr/pgsql-*/bin/psql; do
        [ -x "$p" ] && found="$p"   # the last match is the newest version
    done
    [ -n "$found" ] && echo "$found"
}

server_installed() {   # a PostgreSQL server (not only the client) seems installed
    local p
    for p in /opt/homebrew/opt/postgresql@*/bin/postgres /usr/local/opt/postgresql@*/bin/postgres \
             /Applications/Postgres.app/Contents/Versions/*/bin/postgres \
             /usr/lib/postgresql/*/bin/postgres /usr/pgsql-*/bin/postgres /usr/bin/postgres; do
        [ -x "$p" ] && return 0
    done
    return 1
}

linux_socket_dir() {
    local d
    for d in /var/run/postgresql /run/postgresql /tmp; do
        [ -S "$d/.s.PGSQL.$PG_PORT" ] && { echo "$d"; return; }
    done
}

server_up() {   # something answers on localhost:PG_PORT or on the Linux socket
    (echo > "/dev/tcp/127.0.0.1/$PG_PORT") >/dev/null 2>&1 && return 0
    [ "$PLATFORM" = "linux" ] && [ -n "$(linux_socket_dir)" ] && return 0
    return 1
}

start_hint() {
    if [ "$PLATFORM" = "macos" ]; then
        info "Start it with 'brew services start postgresql@18' (Homebrew) or open Postgres.app."
    else
        info "Start it with 'sudo systemctl start postgresql'."
    fi
}

psql_run() {   # psql_run DATABASE args...
    local db="$1"; shift
    "$PSQL" -X -w -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$db" "$@"
}

psql_value() {   # psql_value DATABASE "SQL"  -> first line of the result, trimmed
    psql_run "$1" -tAc "$2" 2>/dev/null | head -n 1 | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//'
}

database_exists() { [ "$(psql_value postgres "SELECT 1 FROM pg_database WHERE datname = '$1'")" = "1" ]; }

# ---------------------------------------------------------------------------------
# Checks on the arguments
# ---------------------------------------------------------------------------------

case "$DB_NAME" in
    *[!a-z0-9_]*|[0-9]*|"") stop_setup "--db-name must use lowercase letters, digits and underscores only." ;;
esac
if [ "$DB_NAME" = "gostartup" ]; then DEV_DB="gostartup_dev"; else DEV_DB="${DB_NAME}_dev"; fi
VENV_PY="$ROOT/.venv/bin/python"

echo
echo "${C_STEP}GoStartup setup${C_END}"
echo "Folder: $ROOT"

# ---------------------------------------------------------------------------------
# 1. Requirements (and, with permission, installation of what is missing)
# ---------------------------------------------------------------------------------

step 1 "Requirements"
NEED_PYTHON=0
NEED_VENV_PKG=0
if [ "$SKIP_PYTHON" = 1 ]; then
    info "Python ......... not checked (--skip-python)"
elif [ -x "$VENV_PY" ]; then
    ok "Python ......... .venv already exists"
else
    PY="$(find_python)"
    if [ -z "$PY" ]; then
        miss "Python 3.10 or newer"; NEED_PYTHON=1
    elif ! python_has_venv "$PY"; then
        miss "the Python 'venv' module (package python3-venv)"; NEED_VENV_PKG=1
    else
        ok "Python ......... $("$PY" -c 'import sys; print(sys.version.split()[0])') ($PY)"
    fi
fi

PSQL="$(find_psql)"
NEED_POSTGRES=0
IS_LOCAL=0
case "${PG_HOST:-localhost}" in localhost|127.0.0.1|::1|/*) IS_LOCAL=1 ;; esac
if [ -z "$PSQL" ]; then
    miss "PostgreSQL (psql was not found)"; NEED_POSTGRES=1
elif [ "$IS_LOCAL" = 1 ] && ! server_up && ! server_installed; then
    miss "PostgreSQL server (only the psql client is installed)"; NEED_POSTGRES=1
else
    ok "PostgreSQL ..... $PSQL"
fi

MANAGER=""
if [ "$PLATFORM" = "macos" ]; then
    command -v brew >/dev/null 2>&1 && MANAGER="brew"
elif command -v apt-get >/dev/null 2>&1; then
    MANAGER="apt-get"
elif command -v dnf >/dev/null 2>&1; then
    MANAGER="dnf"
fi
NEED_ANY=$((NEED_PYTHON + NEED_VENV_PKG + NEED_POSTGRES))
if [ "$NEED_ANY" -gt 0 ]; then
    if [ -n "$MANAGER" ]; then
        info "installer ...... $MANAGER (used to install what is missing)"
    elif [ "$PLATFORM" = "macos" ]; then
        miss "Homebrew (https://brew.sh), needed to install programs automatically"
    else
        miss "apt-get or dnf, needed to install programs automatically"
    fi
fi

if [ "$CHECK_ONLY" = 1 ]; then
    echo
    if [ "$NEED_ANY" -gt 0 ]; then echo "${C_WARN}Some requirements are missing; run setup without --check-only to install them.${C_END}"
    else echo "${C_OK}All requirements are installed.${C_END}"; fi
    exit 0
fi

if [ "$NEED_POSTGRES" = 1 ] && [ "$IS_LOCAL" = 0 ]; then
    stop_setup "psql is needed to reach the server '$PG_HOST'. Install PostgreSQL (it includes psql): $PG_URL"
fi

manual_links() {
    info "Install the missing programs by hand, then run setup again:"
    [ $((NEED_PYTHON + NEED_VENV_PKG)) -gt 0 ] && info "  Python 3.10 or newer   $PY_URL"
    [ "$NEED_POSTGRES" = 1 ] && info "  PostgreSQL             $PG_URL"
}

if [ "$NEED_ANY" -gt 0 ]; then
    if [ -z "$MANAGER" ]; then
        echo; manual_links
        stop_setup "Python and/or PostgreSQL are missing."
    fi
    echo
    echo "${C_HI}      GoStartup needs programs that are not installed on this computer:${C_END}"
    if [ "$PLATFORM" = "macos" ]; then
        if [ "$NEED_PYTHON" = 1 ]; then
            echo "${C_HI}      - Python 3.13 (Homebrew formula python@3.13)${C_END}"
            info "    about 25 MB, installed in Homebrew's folder for this Mac. License: PSF License 2.0."
        fi
        if [ "$NEED_POSTGRES" = 1 ]; then
            echo "${C_HI}      - PostgreSQL 18 database server (Homebrew formula postgresql@18)${C_END}"
            info "    about 30 MB, started as a background service ('brew services') that listens"
            info "    on localhost:5432 only. Your macOS account '$OS_USER' becomes its administrator;"
            info "    no password is needed on this Mac. License: PostgreSQL License."
        fi
        info "They are installed with Homebrew. Installing them means you accept their license terms."
    else
        if [ "$NEED_PYTHON" = 1 ] || [ "$NEED_VENV_PKG" = 1 ]; then
            echo "${C_HI}      - Python 3 with venv and pip (your distribution's packages, via $MANAGER)${C_END}"
            info "    about 20 MB. License: PSF License 2.0."
        fi
        if [ "$NEED_POSTGRES" = 1 ]; then
            echo "${C_HI}      - PostgreSQL database server (your distribution's package, via $MANAGER)${C_END}"
            info "    about 50 MB, started as a system service that listens on this computer only."
            info "    Then a PostgreSQL role named '$OS_USER' is created, so you sign in without a"
            info "    password through the local socket. License: PostgreSQL License."
        fi
        info "Needs administrator rights: sudo will ask for your Linux password."
        info "Installing them means you accept their license terms."
    fi
    echo
    if [ "$INSTALL_MISSING" = 1 ]; then
        info "--install-missing was given: installing without asking."
    else
        answer=""
        read -r -p "      Install them now? [y/N] " answer || answer=""
        case "$answer" in
            y|Y|yes|YES|Yes) ;;
            *) echo; info "Nothing was installed."; manual_links
               stop_setup "Python and/or PostgreSQL are missing. Run setup again once they are installed." ;;
        esac
    fi

    if [ "$PLATFORM" = "macos" ]; then
        if [ "$NEED_PYTHON" = 1 ]; then
            brew install python@3.13 || stop_setup "Homebrew could not install Python. Install it from $PY_URL"
            PYTHON_CMD="$(brew --prefix python@3.13)/bin/python3.13"
        fi
        if [ "$NEED_POSTGRES" = 1 ]; then
            brew install postgresql@18 && brew services start postgresql@18 ||
                stop_setup "Homebrew could not install or start PostgreSQL. Install Postgres.app instead: $PG_URL"
            PSQL="$(brew --prefix postgresql@18)/bin/psql"
            PG_HOST="${PG_HOST:-localhost}"
        fi
    elif [ "$MANAGER" = "apt-get" ]; then
        PKGS=""
        [ $((NEED_PYTHON + NEED_VENV_PKG)) -gt 0 ] && PKGS="python3 python3-venv python3-pip"
        [ "$NEED_POSTGRES" = 1 ] && PKGS="$PKGS postgresql"
        sudo apt-get update && sudo apt-get install -y $PKGS ||
            stop_setup "apt-get could not install: $PKGS"
    else
        PKGS=""
        [ $((NEED_PYTHON + NEED_VENV_PKG)) -gt 0 ] && PKGS="python3 python3-pip"
        [ "$NEED_POSTGRES" = 1 ] && PKGS="$PKGS postgresql-server postgresql"
        sudo dnf install -y $PKGS || stop_setup "dnf could not install: $PKGS"
        if [ "$NEED_POSTGRES" = 1 ]; then
            sudo postgresql-setup --initdb
            sudo systemctl enable --now postgresql || stop_setup "Could not start the PostgreSQL service."
        fi
    fi

    if [ "$NEED_POSTGRES" = 1 ]; then
        info "Waiting for the new PostgreSQL server..."
        tries=0
        until server_up; do
            tries=$((tries + 1)); [ "$tries" -gt 60 ] && stop_setup "PostgreSQL was installed but does not answer yet. Run setup again in a minute."
            sleep 2
        done
        [ -z "$PSQL" ] && PSQL="$(find_psql)"
        [ -z "$PSQL" ] && stop_setup "PostgreSQL was installed but psql was not found. Open a new terminal and run setup again."
        ok "PostgreSQL installed"
        if [ "$PLATFORM" = "linux" ]; then
            sudo -u postgres createuser --createdb "$OS_USER" 2>/dev/null &&
                ok "PostgreSQL role '$OS_USER' created (sign-in without password)"
        fi
    fi
    if [ $((NEED_PYTHON + NEED_VENV_PKG)) -gt 0 ]; then
        PY="$(find_python)"
        { [ -n "$PY" ] && python_has_venv "$PY"; } ||
            stop_setup "Python 3.10+ with venv is still not available. Install it from $PY_URL"
        ok "Python ready ($PY)"
    fi
fi

# ---------------------------------------------------------------------------------
# 2. Python virtual environment
# ---------------------------------------------------------------------------------

step 2 "Python environment"
if [ "$SKIP_PYTHON" = 1 ]; then
    info "Skipped (--skip-python)."
else
    if [ ! -x "$VENV_PY" ]; then
        PY="${PY:-$(find_python)}"
        [ -n "$PY" ] || stop_setup "Python 3.10 or newer was not found. Install it from $PY_URL, then run setup again."
        info "Creating .venv with: $PY"
        "$PY" -m venv "$ROOT/.venv" && [ -x "$VENV_PY" ] ||
            stop_setup "Could not create the virtual environment .venv (on Debian/Ubuntu: sudo apt-get install python3-venv)."
    else
        info ".venv already exists, reusing it."
    fi
    info "Installing packages from requirements.txt (Flask, psycopg, python-dotenv)..."
    "$VENV_PY" -m pip install --disable-pip-version-check -q -r "$ROOT/requirements.txt" ||
        stop_setup "pip could not install the packages (check your internet connection)."
    ok "Python $("$VENV_PY" -c 'import sys; print(sys.version.split()[0])') with the GoStartup packages is ready in .venv"
fi

# ---------------------------------------------------------------------------------
# 3. PostgreSQL connection
# ---------------------------------------------------------------------------------

step 3 "PostgreSQL connection"
[ -n "$PSQL" ] || stop_setup "psql was not found. Install PostgreSQL: $PG_URL"
info "psql: $PSQL"

if [ -z "$PG_HOST" ]; then
    if [ "$PLATFORM" = "linux" ] && [ -n "$(linux_socket_dir)" ]; then
        PG_HOST="$(linux_socket_dir)"   # local socket: Linux signs you in without a password
    else
        PG_HOST="localhost"
    fi
fi
if [ -z "$PG_USER" ]; then
    read -r -p "      PostgreSQL user name (press Enter for '$OS_USER') " PG_USER || PG_USER=""
    PG_USER="${PG_USER:-$OS_USER}"
fi
if [ -n "${PGPASSWORD:-}" ]; then
    info "Using the password already set in the PGPASSWORD environment variable."
else
    pw=""
    read -r -s -p "      Password for '$PG_USER' (press Enter if none) " pw || pw=""
    echo
    if [ -n "$pw" ]; then export PGPASSWORD="$pw"; PASSWORD_WAS_SET=1; fi
    pw=""
fi
export PGCLIENTENCODING="UTF8"
export PGOPTIONS="-c client_min_messages=warning"   # hide harmless NOTICE lines

SERVER_VERSION="$(psql_value postgres "SHOW server_version")"
if [ -z "$SERVER_VERSION" ] && [ "$PLATFORM" = "linux" ] && [ "$PG_USER" = "$OS_USER" ] &&
   psql_run postgres -c "SELECT 1" 2>&1 | grep -q "role \"$OS_USER\" does not exist"; then
    warn "PostgreSQL has no role named '$OS_USER' yet."
    info "Setup can create it (allowed to create databases) with sudo, so that you sign in"
    info "through the local socket without a password."
    if [ "$INSTALL_MISSING" = 1 ] || confirm "Create the role now?"; then
        sudo -u postgres createuser --createdb "$OS_USER" && SERVER_VERSION="$(psql_value postgres "SHOW server_version")"
    fi
fi
[ -n "$SERVER_VERSION" ] || {
    psql_run postgres -c "SELECT 1" 2>&1 | tail -1 | sed 's/^/      /'
    start_hint
    stop_setup "Could not connect to PostgreSQL at $PG_HOST:$PG_PORT as '$PG_USER'. Check the user name and password (or --pg-user / --pg-host)."
}
ok "Connected to PostgreSQL $SERVER_VERSION at $PG_HOST:$PG_PORT as '$PG_USER'"

CAN_CREATE="$(psql_value postgres "SELECT rolcreatedb OR rolsuper FROM pg_roles WHERE rolname = current_user")"
if [ "$CAN_CREATE" != "t" ] && [ "$SKIP_DATABASE" = 0 ]; then
    stop_setup "User '$PG_USER' is not allowed to create databases. Use --pg-user with an administrator, or ask for the CREATEDB privilege."
fi

# ---------------------------------------------------------------------------------
# 4. Database + matching functions and triggers
# ---------------------------------------------------------------------------------

step 4 "Database '$DB_NAME'"
if [ "$SKIP_DATABASE" = 1 ]; then
    info "Skipped (--skip-database)."
else
    CREATE_DB=1
    if database_exists "$DB_NAME"; then
        warn "Database '$DB_NAME' already exists."
        if ! confirm "Re-create it? This DELETES everything in it and reloads the sample data."; then
            CREATE_DB=0
            info "Keeping the existing database; only the functions and triggers are (re)installed."
        fi
    fi
    if [ "$CREATE_DB" = 1 ]; then
        # The team's script uses Windows line endings and the name "gostartup":
        # run a copy with Unix line endings, pointed at DB_NAME.
        TMP_SQL="$(mktemp "${TMPDIR:-/tmp}/gostartup_setup.XXXXXX")"
        tr -d '\r' < "$ROOT/database/ziad_belcadi_team_11_database_setup.sql" |
            sed -e "s/^DROP DATABASE IF EXISTS gostartup;/DROP DATABASE IF EXISTS $DB_NAME;/" \
                -e "s/^CREATE DATABASE gostartup;/CREATE DATABASE $DB_NAME;/" \
                -e "s/^\\\\c gostartup\$/\\\\c $DB_NAME/" > "$TMP_SQL"
        info "Creating '$DB_NAME' and loading the sample data (about 33,000 rows, takes a few seconds)..."
        psql_run postgres -q -v ON_ERROR_STOP=1 -f "$TMP_SQL"
        code=$?
        rm -f "$TMP_SQL"
        [ "$code" = 0 ] || stop_setup "The database script failed (see the message above). If it says the database is being accessed by other users, stop the GoStartup server and close other sessions on '$DB_NAME', then run setup again."
        ok "Database '$DB_NAME' created with $(psql_value "$DB_NAME" "SELECT count(*) FROM student") students"
    fi
    info "Installing the matching functions, triggers and indexes..."
    psql_run "$DB_NAME" -q -v ON_ERROR_STOP=1 -f "$ROOT/database/team_11_triggers_and_functions.sql" ||
        stop_setup "The triggers script failed (see the message above)."
    ok "$(psql_value "$DB_NAME" "SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal") triggers installed in '$DB_NAME'"
fi

# ---------------------------------------------------------------------------------
# 5. Copy used by the test suites
# ---------------------------------------------------------------------------------

step 5 "Test copy '$DEV_DB'"
if [ "$SKIP_DATABASE" = 1 ] || [ "$NO_DEV_COPY" = 1 ]; then
    info "Skipped."
else
    MAKE_COPY=1
    if database_exists "$DEV_DB"; then
        confirm "Database '$DEV_DB' already exists. Replace it with a fresh copy of '$DB_NAME'?" || MAKE_COPY=0
    fi
    if [ "$MAKE_COPY" = 1 ]; then
        if psql_run postgres -q -c "DROP DATABASE IF EXISTS $DEV_DB" &&
           psql_run postgres -q -c "CREATE DATABASE $DEV_DB TEMPLATE $DB_NAME"; then
            ok "'$DEV_DB' created (the test suites only ever write to this copy)"
        else
            warn "Could not create '$DEV_DB' (is someone connected to '$DB_NAME'?). The app works without it; only the test suites need it."
        fi
    else
        info "Keeping the existing '$DEV_DB'."
    fi
fi

# ---------------------------------------------------------------------------------
# 6. Settings file .env
# ---------------------------------------------------------------------------------

step 6 "Settings file .env"
WRITE_ENV=1
if [ -f "$ROOT/.env" ]; then
    confirm ".env already exists. Overwrite it with the settings used now?" || WRITE_ENV=0
fi
if [ "$WRITE_ENV" = 1 ]; then
    SECRET_KEY="$(od -An -tx1 -N32 /dev/urandom | tr -d ' \n')"
    PW="${PGPASSWORD:-}"
    PW="${PW//\\/\\\\}"     # escape backslashes and double quotes for python-dotenv
    PW="${PW//\"/\\\"}"
    umask 077
    cat > "$ROOT/.env" <<EOF
# Local settings written by setup.sh. This file is ignored by git: never commit it.
DB_HOST=$PG_HOST
DB_PORT=$PG_PORT
DB_NAME=$DB_NAME
DB_USER=$PG_USER
DB_PASSWORD="$PW"
SECRET_KEY=$SECRET_KEY
EOF
    PW=""
    ok ".env written (DB_NAME=$DB_NAME, DB_USER=$PG_USER, DB_HOST=$PG_HOST)"
else
    info "Keeping the existing .env."
fi

# ---------------------------------------------------------------------------------
# Final check: connect the way the app does (settings from .env)
# ---------------------------------------------------------------------------------

[ "$PASSWORD_WAS_SET" = 1 ] && unset PGPASSWORD
echo
echo "${C_STEP}Final check${C_END}"
if [ -x "$VENV_PY" ]; then
    "$VENV_PY" - <<'EOF' || stop_setup "Fix the values in .env, then run setup again."
import psycopg, config
c = config.Config
try:
    with psycopg.connect(host=c.DB_HOST, port=c.DB_PORT, dbname=c.DB_NAME, user=c.DB_USER,
                         password=c.DB_PASSWORD, connect_timeout=5) as conn:
        students = conn.execute("SELECT count(*) FROM student").fetchone()[0]
        triggers = conn.execute("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal").fetchone()[0]
    print("      OK   the app connects to %s as %s: %d students, %d triggers" % (c.DB_NAME, c.DB_USER, students, triggers))
except Exception as e:
    print("      FAIL the app could not connect with the settings in .env: %s" % e)
    raise SystemExit(1)
EOF
else
    warn "No .venv found, so the connection check was skipped."
fi

echo
echo "${C_OK}GoStartup is ready.${C_END}"
echo "Start it with:   .venv/bin/python run.py"
echo "Then open:       http://127.0.0.1:5000   (demo accounts are listed on the sign-in page)"
echo "Phone on Wi-Fi:  .venv/bin/python run.py --lan"
exit 0
