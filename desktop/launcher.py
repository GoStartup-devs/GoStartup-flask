####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# GoStartup desktop launcher, packaged as GoStartup.exe (see build_exe.ps1).       #
# Double-click it: the first time it runs a short setup (PostgreSQL + database),   #
# then it starts the GoStartup web server on this PC and opens it in its own app   #
# window. Closing that window stops GoStartup.                                     #
#                                                                                  #
#   GoStartup.exe                  app window (Microsoft Edge app mode)            #
#   GoStartup.exe --browser        open in the normal web browser instead          #
#   GoStartup.exe --lan            also serve phones on the same Wi-Fi (PWA)       #
#   GoStartup.exe --setup          run the first-time setup again                  #
#   GoStartup.exe --reset-database re-create the database with fresh sample data   #
#   GoStartup.exe --port 5050      use another port (default 5000, or next free)   #
#                                                                                  #
# From the source code: python -m desktop.launcher [options]                       #
# Team 11, last updated: Dec 6, 2026                                               #
####################################################################################

import argparse
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser

# Running as "python desktop/launcher.py" from the repo: make "app" importable
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not getattr(sys, "frozen", False) and REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import dotenv_values  # noqa: E402

from desktop import firstrun  # noqa: E402

APP_NAME = "GoStartup"
FROZEN = getattr(sys, "frozen", False)


def settings_path():
    """Where the settings live.

    GoStartup.exe: a ".env" next to the exe if someone put one there, otherwise
    %APPDATA%\\GoStartup\\settings.env. From the source code: the repo's .env.
    """
    if FROZEN:
        beside = os.path.join(os.path.dirname(sys.executable), ".env")
        if os.path.exists(beside):
            return beside
    else:
        repo_env = os.path.join(REPO_ROOT, ".env")
        if os.path.exists(repo_env):
            return repo_env
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_NAME, "settings.env")


def load_settings(path):
    if not os.path.exists(path):
        return None
    values = {k: v for k, v in dotenv_values(path).items() if v is not None}
    needed = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    return values if all(k in values for k in needed) else None


def lan_address():
    """Best guess of this PC's address on the local network (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            return probe.getsockname()[0]
    except OSError:
        return "this-pc-ip"


def find_app_browser():
    """Microsoft Edge (part of Windows 10/11) or Google Chrome, for the app window."""
    candidates = []
    for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            candidates.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
            candidates.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def start_server(app, host, first_port):
    """Start the web server in a background thread on the first free port."""
    from werkzeug.serving import make_server
    last_error = None
    for port in range(first_port, first_port + 20):
        try:
            server = make_server(host, port, app, threaded=True)
        except OSError as e:   # port already used
            last_error = e
            continue
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, port
    raise RuntimeError("no free port between %d and %d (%s)" % (first_port, first_port + 19, last_error))


def wait_for_enter_or_ctrl_c(message):
    print(message)
    try:
        input()
    except (KeyboardInterrupt, EOFError):
        pass


def parse_args(argv):
    parser = argparse.ArgumentParser(prog=APP_NAME, description="Start GoStartup on this PC.")
    parser.add_argument("--browser", action="store_true",
                        help="open GoStartup in the normal web browser instead of an app window")
    parser.add_argument("--lan", action="store_true",
                        help="also let phones on the same Wi-Fi open GoStartup (installable web app)")
    parser.add_argument("--port", type=int, default=5000, help="first port to try (default 5000)")
    parser.add_argument("--setup", action="store_true", help="run the first-time setup again")
    parser.add_argument("--reset-database", action="store_true",
                        help="re-create the database with fresh sample data (asks first)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    print("GoStartup - skills, projects and teams for AUI students")
    print("CSC 3326 Database Systems, Team 11")

    # 1. Settings (first-time setup when there are none)
    path = settings_path()
    settings = load_settings(path)
    if settings is None or args.setup:
        settings = firstrun.run_wizard(path, current=settings or {}, reset=args.reset_database)
        if settings is None:
            return 1
    else:
        print("Settings: %s" % path)
        if not firstrun.port_open(settings["DB_HOST"], settings["DB_PORT"], timeout=2):
            print()
            print("PostgreSQL does not answer on %s:%s." % (settings["DB_HOST"], settings["DB_PORT"]))
            print("Start the 'postgresql-x64-NN' service (Windows key > Services), or run")
            print("'GoStartup.exe --setup' to change the database settings.")
            return 1
        if not firstrun.prepare_database(settings, reset=args.reset_database):
            print("Run 'GoStartup.exe --setup' to check the database settings.")
            return 1

    # 2. The Flask app reads its configuration from the environment when imported
    for key, value in settings.items():
        os.environ[key] = str(value)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    from app import create_app
    app = create_app()

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    server, port = start_server(app, host, args.port)
    url = "http://127.0.0.1:%d/" % port
    print()
    print("GoStartup is running at %s" % url)
    if args.lan:
        print("Phones on the same Wi-Fi: http://%s:%d/  (then 'Add to Home Screen')" % (lan_address(), port))
        print("Windows may ask to allow GoStartup through the firewall: allow private networks.")

    # 3. The window
    try:
        browser = None if args.browser else find_app_browser()
        if browser:
            profile = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                                   APP_NAME, "window")
            started = time.time()
            window = subprocess.Popen([browser, "--app=" + url, "--user-data-dir=" + profile,
                                       "--no-first-run", "--no-default-browser-check",
                                       "--window-size=1280,860"])
            print("The GoStartup window is open. Close it to quit (or press Ctrl+C here).")
            window.wait()
            if time.time() - started < 5:
                # Another GoStartup window already owned the profile and took the request
                wait_for_enter_or_ctrl_c("GoStartup opened in the existing window. Press Enter here to quit.")
        else:
            webbrowser.open(url)
            wait_for_enter_or_ctrl_c("GoStartup opened in your web browser. Press Enter here to quit.")
    except KeyboardInterrupt:
        pass
    finally:
        print("Stopping GoStartup...")
        server.shutdown()
    return 0


def run():
    try:
        code = main()
    except KeyboardInterrupt:
        code = 0
    except Exception as e:   # keep the window open so the message can be read
        print()
        print("GoStartup stopped because of an error: %s" % e)
        code = 1
    if FROZEN and code != 0:
        try:
            input("Press Enter to close this window...")
        except (KeyboardInterrupt, EOFError):
            pass
    sys.exit(code)


if __name__ == "__main__":
    run()
