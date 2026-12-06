#!/bin/bash
# GoStartup for macOS: double-click this file to start GoStartup in Terminal.
# The first time, macOS asks for confirmation because the app is not signed by
# Apple (right-click > Open, or System Settings > Privacy & Security > Open Anyway).
cd "$(dirname "$0")" || exit 1
# This file was approved by the user; let the program next to it run as well.
xattr -d com.apple.quarantine ./GoStartup 2>/dev/null
exec ./GoStartup "$@"
