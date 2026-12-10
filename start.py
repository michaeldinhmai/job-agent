"""One-step launcher: sets job-agent up on first run, then opens the dashboard.

Run it with start.bat (Windows) or start.command / start.sh (macOS, Linux),
or directly: python start.py

Uses only the standard library, because it runs before anything is installed.
Each run checks, in order:
  1. Python is 3.11 or newer.
  2. A private environment (.venv) exists in this folder; creates it if not.
  3. Its packages match requirements.txt; installs them if that file changed.
  4. The browser used for pre-filling applications is installed (once).
Then it starts the dashboard and opens it in your browser. If the dashboard
is already running, it just opens it.
"""

from __future__ import annotations

import hashlib
import socket
import subprocess
import sys
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
URL = "http://127.0.0.1:5151"
MIN_PYTHON = (3, 11)


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def requirements_hash() -> str:
    return hashlib.sha256((ROOT / "requirements.txt").read_bytes()).hexdigest()


def run(*cmd) -> None:
    subprocess.run([str(c) for c in cmd], check=True)


def dashboard_running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", 5151)) == 0


def setup() -> None:
    if not venv_python().exists():
        print("First run: creating a private Python environment in .venv ...")
        venv.create(VENV, with_pip=True)

    marker = VENV / ".requirements-hash"
    if not marker.exists() or marker.read_text() != requirements_hash():
        print("Installing job-agent's packages (a minute or two the first time) ...")
        run(venv_python(), "-m", "pip", "install", "--disable-pip-version-check", "-q",
            "-r", ROOT / "requirements.txt")
        marker.write_text(requirements_hash())

    browser_marker = VENV / ".playwright-chromium"
    if not browser_marker.exists():
        print("Installing the browser used to pre-fill applications (one time, about 150 MB) ...")
        try:
            run(venv_python(), "-m", "playwright", "install", "chromium")
            browser_marker.write_text("ok")
        except subprocess.CalledProcessError:
            # Everything except pre-filling works without it; try again next start.
            print("Couldn't install it now. Everything else works; it will retry next time.")


def main() -> int:
    if sys.version_info < MIN_PYTHON:
        print(f"job-agent needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer; this is "
              f"{sys.version.split()[0]}. Get it from https://www.python.org/downloads/")
        return 1
    if dashboard_running():
        print(f"job-agent is already running: {URL}")
        webbrowser.open(URL)
        return 0
    try:
        setup()
    except subprocess.CalledProcessError:
        print("\nSetup didn't finish (see the messages above). Check your internet "
              "connection and run start again. On Debian or Ubuntu, install the "
              "python3-venv package first.")
        return 1
    print(f"\nStarting job-agent at {URL}  (close this window to stop it)\n")
    return subprocess.call([str(venv_python()), str(ROOT / "run_ui.py"), "--open"])


if __name__ == "__main__":
    raise SystemExit(main())
