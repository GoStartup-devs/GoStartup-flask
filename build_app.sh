#!/usr/bin/env bash
####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# Builds the GoStartup desktop app on macOS or Linux, the same way build_exe.ps1   #
# does on Windows, and packs it for sharing:                                       #
#   macOS: dist/GoStartup-macOS-<arch>.zip  (GoStartup.command + GoStartup)        #
#   Linux: dist/GoStartup-Linux-<arch>.tar.gz                                      #
# Needs the .venv made by setup.sh (or: python3 -m venv .venv).                    #
#                                                                                  #
# Team 11, last updated: Dec 6, 2026                                               #
# Usage: ./build_app.sh                                                            #
####################################################################################

set -u
cd "$(dirname "$0")" || exit 1
ROOT="$(pwd)"
PY="$ROOT/.venv/bin/python"

if [ ! -x "$PY" ]; then
    echo "No .venv found. Run ./setup.sh first (or: python3 -m venv .venv)." >&2
    exit 1
fi

echo "Installing the app and build packages (PyInstaller, Pillow)..."
"$PY" -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-build.txt || {
    echo "pip failed." >&2; exit 1; }

echo "Building dist/GoStartup (takes a minute)..."
"$PY" -m PyInstaller --noconfirm --clean --log-level WARN \
    --distpath "$ROOT/dist" --workpath "$ROOT/build" "$ROOT/packaging/gostartup.spec" || {
    echo "The build failed (see the messages above)." >&2; exit 1; }
[ -x "$ROOT/dist/GoStartup" ] || { echo "dist/GoStartup is missing." >&2; exit 1; }

# Pack it with the start helper and a short read-me
ARCH="$(uname -m)"
STAGE="$ROOT/build/package/GoStartup"
rm -rf "$ROOT/build/package" && mkdir -p "$STAGE"
cp "$ROOT/dist/GoStartup" "$STAGE/GoStartup"
chmod 755 "$STAGE/GoStartup"

if [ "$(uname -s)" = "Darwin" ]; then
    case "$ARCH" in arm64) LABEL="AppleSilicon" ;; *) LABEL="Intel" ;; esac
    cp "$ROOT/packaging/GoStartup.command" "$STAGE/GoStartup.command"
    chmod 755 "$STAGE/GoStartup.command"
    cat > "$STAGE/READ ME.txt" <<'EOF'
GoStartup for macOS
-------------------
Double-click "GoStartup.command". A Terminal window runs the first-time setup and
then opens GoStartup in its own window.

The app is not signed by Apple, so the first time macOS blocks it:
  - macOS 14 or older: right-click "GoStartup.command" > Open > Open.
  - macOS 15 or newer: try to open it once, then System Settings > Privacy &
    Security > "Open Anyway".

Quit the GoStartup window (Cmd+Q) to stop GoStartup.
Options (run in Terminal): ./GoStartup --browser | --lan | --setup | --reset-database
EOF
    OUT="$ROOT/dist/GoStartup-macOS-$LABEL.zip"
    rm -f "$OUT"
    ( cd "$ROOT/build/package" && ditto -c -k --keepParent GoStartup "$OUT" )
else
    case "$ARCH" in x86_64) LABEL="x64" ;; aarch64|arm64) LABEL="arm64" ;; *) LABEL="$ARCH" ;; esac
    cat > "$STAGE/READ ME.txt" <<'EOF'
GoStartup for Linux
-------------------
Open a terminal in this folder and run:   ./GoStartup
The first time, a short setup finds (or, with your permission, installs) PostgreSQL
and creates the database. Then GoStartup opens in a Chrome/Chromium/Edge app window
if one is installed, or in your web browser. Close the window to stop GoStartup.

Options: ./GoStartup --browser | --lan | --setup | --reset-database
EOF
    OUT="$ROOT/dist/GoStartup-Linux-$LABEL.tar.gz"
    rm -f "$OUT"
    tar -C "$ROOT/build/package" -czf "$OUT" GoStartup
fi

echo
echo "Built dist/GoStartup and $(basename "$OUT")."
