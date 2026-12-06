# -*- mode: python ; coding: utf-8 -*-
####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# PyInstaller recipe for the GoStartup desktop app: one file containing Python,    #
# Flask, psycopg (with libpq), the app's templates and static files, and the two   #
# SQL scripts used by the first-run setup. PyInstaller builds for the system it    #
# runs on: GoStartup.exe on Windows (build_exe.ps1), GoStartup on macOS and Linux  #
# (build_app.sh). The GitHub Actions workflow builds all three.                    #
#                                                                                  #
# Team 11, last updated: Dec 6, 2026                                               #
####################################################################################

import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))


def here(*parts):
    return os.path.join(ROOT, *parts)


datas = [
    (here("app", "templates"), os.path.join("app", "templates")),
    (here("app", "static"), os.path.join("app", "static")),
    (here("database", "ziad_belcadi_team_11_database_setup.sql"), "database"),
    (here("database", "team_11_triggers_and_functions.sql"), "database"),
]
binaries = []
hiddenimports = collect_submodules("app") + collect_submodules("desktop")

# psycopg's C speed-ups and the bundled libpq DLLs
for package in ("psycopg_binary",):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    [here("desktop", "launcher.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="GoStartup",
    console=True,          # the console shows the first-run setup and the status
    # Windows and macOS show an icon (converted from the PNG by Pillow); Linux has none
    icon=here("app", "static", "img", "icons", "icon-512.png") if sys.platform in ("win32", "darwin") else None,
    upx=False,
    debug=False,
    strip=False,
    runtime_tmpdir=None,
)
