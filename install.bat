@echo off
rem Installs what VibeStrings needs in the folder .venv, next to this file. Run it again after an update that adds a dependency.
rem "install.bat nopause" does not wait for a key at the end.
setlocal
cd /d "%~dp0"
title VibeStrings - installation

if exist ".venv\Scripts\python.exe" goto check

rem A Python from 3.10 with Tkinter: the launcher "py" first, then the one of the PATH.
set "FOUND="
for %%V in (3.13 3.12 3.11 3.10 3.14) do if not defined FOUND call :try py -%%V
if not defined FOUND call :try python
if not defined FOUND goto nopython
echo Creating .venv with: %FOUND%
%FOUND% -m venv .venv
if errorlevel 1 goto failed

:check
".venv\Scripts\python.exe" -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto badvenv
echo Installing the dependencies. The first time takes a few minutes.
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e "python[gui]"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "import numpy, scipy, numba, sounddevice, vibestrings.gui.app"
if errorlevel 1 goto failed
echo.
echo VibeStrings is installed. Start it with launch.bat.
if /i not "%~1"=="nopause" pause
exit /b 0

:try
%* -c "import sys, tkinter, venv; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 set "FOUND=%*"
exit /b 0

:nopython
echo Python 3.10 or newer, with Tkinter, was not found.
echo Install it from https://www.python.org/downloads/windows/ ^(keep "tcl/tk" ticked^), then run install.bat again.
goto stop

:badvenv
echo The Python of the folder .venv does not work any more, is older than 3.10 or has no Tkinter.
echo Delete the folder .venv, then run install.bat again.
goto stop

:failed
echo.
echo The installation did not finish: see the message above.

:stop
if /i not "%~1"=="nopause" pause
exit /b 1
