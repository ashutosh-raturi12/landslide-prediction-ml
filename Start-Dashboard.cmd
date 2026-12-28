@echo off
setlocal
cd /d "%~dp0"
set "PY=venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
echo Landslide Guard
echo Keep this window open. Use the local address printed below.
echo Press Ctrl+C to stop the server.
"%PY%" app.py --open
if errorlevel 1 (
    echo Check the Python environment and dependencies as described in README.md.
    pause
)
