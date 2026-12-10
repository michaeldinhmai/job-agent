@echo off
rem Double-click to set up (first run) and open job-agent.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 start.py & goto :done)
where python >nul 2>nul && (python start.py & goto :done)
echo job-agent needs Python 3.11 or newer, and it isn't installed.
echo Opening the download page. During install, tick "Add python.exe to PATH",
echo then double-click start.bat again.
start https://www.python.org/downloads/
:done
echo.
pause
