@echo off
rem GoStartup one-step setup: double-click this file (it runs setup.ps1).
rem Extra options can be passed on, e.g.  setup.cmd -PgUser postgres
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
echo.
pause
