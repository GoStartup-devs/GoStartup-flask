####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# GoStartup desktop launcher, packaged as GoStartup.exe (Windows) and GoStartup    #
# (macOS, Linux) by build_exe.ps1 / build_app.sh / the GitHub Actions workflow.    #
# The first time it runs a short setup (PostgreSQL + database); then it starts     #
# the GoStartup web server on this computer and opens it in its own app window.    #
#                                                                                  #
#   GoStartup                   app window (Edge or Chrome app mode)               #
#   GoStartup --browser         open in the normal web browser instead             #
#   GoStartup --lan             also serve phones on the same Wi-Fi (PWA)          #
#   GoStartup --setup           run the first-time setup again                     #
#   GoStartup --reset-database  re-create the database with fresh sample data      #
#   GoStartup --port 5050       first port to try (default 5000, or next free)     #
#   GoStartup --settings FILE   use another settings file                          #
#                                                                                  #
# From the source code: python -m desktop.launcher [options]                       #
# Team 11, last updated: Dec 6, 2026                                               #
####################################################################################

import argparse
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

# Running as "python desktop/launcher.py" from the repo: make "app" importable
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not getattr(sys, "frozen", False) and REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import dotenv_values  # noqa: E402

from desktop import firstrun  # noqa: E402
from desktop.firstrun import PLATFORM  # noqa: E402
from version import __version__  # noqa: E402

APP_NAME = "GoStartup"
FROZEN = getattr(sys, "frozen", False)
PROGRAM = "GoStartup.exe" if PLATFORM == "windows" else "GoStartup"


def user_folder(kind):
    """Per-user folder for GoStartup's settings ("config") or window profile ("data")."""
    home = os.path.expanduser("~")
    if PLATFORM == "windows":
        var = "APPDATA" if kind == "config" else "LOCALAPPDATA"
        return os.path.join(os.environ.get(var) or home, APP_NAME)
    if PLATFORM == "macos":
        return os.path.join(home, "Library", "Application Support", APP_NAME)
    if kind == "config":
        return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "gostartup")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share"), "gostartup")


def settings_path(override=None):
    """Where the settings live.

    --settings FILE wins. The packaged app also accepts a ".env" placed next to it;
    from the source code, the repo's .env is used. Otherwise the per-user file:
    Windows %APPDATA%\\GoStartup\\settings.env, macOS ~/Library/Application
    Support/GoStartup/settings.env, Linux ~/.config/gostartup/settings.env.
    """
    if override:
        return os.path.abspath(override)
    if FROZEN:
        beside = os.path.join(os.path.dirname(sys.executable), ".env")
        if os.path.exists(beside):
            return beside
    else:
        repo_env = os.path.join(REPO_ROOT, ".env")
        if os.path.exists(repo_env):
            return repo_env
    return os.path.join(user_folder("config"), "settings.env")


def load_settings(path):
    if not os.path.exists(path):
        return None
    values = {k: (v if v is not None else "") for k, v in dotenv_values(path).items()}
    needed = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER")
    if not all(values.get(k) for k in needed):
        return None
    values.setdefault("DB_PASSWORD", "")
    return values


def lan_address():
    """Best guess of this computer's address on the local network (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            return probe.getsockname()[0]
    except OSError:
        return "this-computer-ip"


def find_app_browser():
    """A Chromium-based browser (Edge, Chrome, Chromium, Brave) for the app window."""
    if PLATFORM == "windows":
        candidates = []
        for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if base:
                candidates.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
                candidates.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
        return next((p for p in candidates if os.path.exists(p)), None)
    if PLATFORM == "macos":
        apps = [("Google Chrome", "Google Chrome"), ("Microsoft Edge", "Microsoft Edge"),
                ("Chromium", "Chromium"), ("Brave Browser", "Brave Browser")]
        for folder in ("/Applications", os.path.expanduser("~/Applications")):
            for bundle, binary in apps:
                path = os.path.join(folder, bundle + ".app", "Contents", "MacOS", binary)
                if os.path.exists(path):
                    return path
        return None
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None   # no desktop session (for example over SSH)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                 "microsoft-edge", "microsoft-edge-stable", "brave-browser"):
        path = shutil.which(name)
        if path:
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


def running_gostartups(first_port):
    """GoStartup servers already answering on this computer: [(port, info)]."""
    found = []
    for port in range(first_port, first_port + 20):
        if not firstrun.port_open("127.0.0.1", port, timeout=0.2):
            continue
        info = None
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=2) as reply:
                data = json.loads(reply.read().decode("utf-8"))
                if data.get("app") == "GoStartup":
                    info = data
        except urllib.error.HTTPError as e:
            # GoStartup before 1.2 has no /api/ping, but its own error page names it
            if b"GoStartup" in e.read():
                info = {"app": "GoStartup", "version": "older than 1.2", "database": "unknown"}
        except (OSError, ValueError):
            pass
        if info:
            found.append((port, info))
    return found


def open_window(url, use_browser):
    """Open GoStartup in its app window (or the web browser). Returns the window process."""
    browser = None if use_browser else find_app_browser()
    if browser:
        profile = os.path.join(user_folder("data"), "window")
        return subprocess.Popen([browser, "--app=" + url, "--user-data-dir=" + profile,
                                 "--no-first-run", "--no-default-browser-check",
                                 "--window-size=1280,860"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    webbrowser.open(url)
    return None


def wait_for_enter(message):
    print(message)
    try:
        input()
    except (KeyboardInterrupt, EOFError):
        pass


def parse_args(argv):
    parser = argparse.ArgumentParser(prog=PROGRAM, description="Start GoStartup on this computer.")
    parser.add_argument("--browser", action="store_true",
                        help="open GoStartup in the normal web browser instead of an app window")
    parser.add_argument("--lan", action="store_true",
                        help="also let phones on the same Wi-Fi open GoStartup (installable web app)")
    parser.add_argument("--port", type=int, default=5000, help="first port to try (default 5000)")
    parser.add_argument("--setup", action="store_true", help="run the first-time setup again")
    parser.add_argument("--reset-database", action="store_true",
                        help="re-create the database with fresh sample data (asks first)")
    parser.add_argument("--settings", metavar="FILE", help="use this settings file")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    print("GoStartup %s - skills, projects and teams for AUI students" % __version__)
    print("CSC 3326 Database Systems, Team 11")

    # 1. Settings (first-time setup when there are none)
    path = settings_path(args.settings)
    settings = load_settings(path)
    if settings is None or args.setup:
        settings = firstrun.run_wizard(path, current=settings or {}, reset=args.reset_database)
        if settings is None:
            return 1
    else:
        print("Settings: %s" % path)
        if not firstrun.server_reachable(settings["DB_HOST"], settings["DB_PORT"]):
            print()
            print("PostgreSQL does not answer on %s:%s." % (settings["DB_HOST"], settings["DB_PORT"]))
            for line in firstrun.start_hint():
                print(line)
            print("Or run '%s --setup' to change the database settings." % PROGRAM)
            return 1
        if not firstrun.prepare_database(settings, reset=args.reset_database):
            print("Run '%s --setup' to check the database settings." % PROGRAM)
            return 1

    # 2. A GoStartup that is already running? Reuse the same one; warn about any other,
    #    because windows and shortcuts that point to its address show that copy instead.
    for port, info in running_gostartups(args.port):
        if info.get("version") == __version__ and info.get("database") == settings["DB_NAME"] and not args.lan:
            url = "http://127.0.0.1:%d/" % port
            print()
            print("GoStartup %s is already running at %s (database %s)." % (__version__, url, info["database"]))
            print("Opening its window instead of starting a second copy.")
            open_window(url + "?client=desktop", args.browser)
            return 0
        print()
        print("NOTE: another GoStartup is still running at http://127.0.0.1:%d/" % port)
        print("      (version %s, database %s)." % (info.get("version"), info.get("database", "unknown")))
        print("      A window or shortcut that opens that address shows that copy, not this one.")
        print("      Close it: its console window, or Task Manager > GoStartup.")

    # 3. The Flask app reads its configuration from the environment when imported
    for key, value in settings.items():
        os.environ[key] = str(value)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    from app import create_app
    app = create_app()

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    server, port = start_server(app, host, args.port)
    url = "http://127.0.0.1:%d/" % port
    # Marks this browser as the desktop app: no "Install the app" offer (see app/__init__.py)
    open_url = url + "?client=desktop"
    print()
    print("GoStartup %s is running at %s (database %s)" % (__version__, url, settings["DB_NAME"]))
    if args.lan:
        print("Phones on the same Wi-Fi: http://%s:%d/  (then 'Add to Home Screen')" % (lan_address(), port))
        print("The firewall may ask to allow GoStartup: allow it on private networks.")

    # 4. The window
    try:
        started = time.time()
        window = open_window(open_url, args.browser)
        if window is not None:
            if PLATFORM == "macos":
                print("The GoStartup window is open. Quit it (Cmd+Q) to stop GoStartup,")
                print("or press Ctrl+C here.")
            else:
                print("The GoStartup window is open. Close it to quit (or press Ctrl+C here).")
            window.wait()
            if time.time() - started < 5:
                # Another GoStartup window already owned the profile and took the request
                wait_for_enter("GoStartup opened in the existing window. Press Enter here to quit.")
        else:
            wait_for_enter("GoStartup opened in your web browser. Press Enter here to quit.")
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
