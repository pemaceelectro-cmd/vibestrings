@echo off
rem Starts the window of VibeStrings, and installs it first if needed.
setlocal
cd /d "%~dp0"
title VibeStrings

if exist ".venv\Scripts\python.exe" goto start
echo VibeStrings is not installed yet.
call .\install.bat nopause
if errorlevel 1 goto stop

:start
".venv\Scripts\python.exe" -m vibestrings.gui %*
if not errorlevel 1 exit /b 0
echo.
echo VibeStrings stopped with an error: see the message above. If a module is missing, run install.bat.

:stop
pause
exit /b 1
