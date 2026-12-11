"""Entry point of the installed Windows app (built by installer/build.ps1).

    job-agent.exe               start the dashboard and open it in the browser
    job-agent.exe <command>     run a command, same as `python -m jobagent <command>`
                                (the daily schedule runs `job-agent.exe digest`)

Settings, listings and resumes live in %LOCALAPPDATA%\\job-agent, not in the
install folder, so updating or uninstalling the app keeps them.
"""

import os
import socket
import sys
import threading
import webbrowser

PORT = int(os.environ.get("JOB_AGENT_PORT") or 5151)  # same rule as jobagent.webapp
URL = f"http://127.0.0.1:{PORT}"


def already_running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def install_browser_once(root) -> None:
    """Download the browser used to pre-fill applications, the first time only."""
    import subprocess

    marker = root / ".playwright-chromium"
    if marker.exists():
        return
    from playwright._impl._driver import compute_driver_executable, get_driver_env

    node, cli_js = compute_driver_executable()
    result = subprocess.run([node, cli_js, "install", "chromium"], env=get_driver_env(),
                            capture_output=True, text=True)
    if result.returncode == 0:
        marker.write_text("installed\n", encoding="utf-8")
    else:
        print("Couldn't download the browser used to pre-fill applications; "
              "job-agent will try again next time it starts.")


def main() -> None:
    if sys.argv[1:]:
        from jobagent import cli
        cli.main(sys.argv[1:])
        return
    if already_running():
        webbrowser.open(URL)
        return
    from jobagent.db import ROOT

    ROOT.mkdir(parents=True, exist_ok=True)
    print("job-agent is running at", URL)
    print("Your data is in", ROOT)
    print("Keep this window open while you use job-agent. Close it to stop.\n")
    threading.Thread(target=install_browser_once, args=(ROOT,), daemon=True).start()
    threading.Timer(1.5, webbrowser.open, [URL]).start()
    from jobagent.webapp import main as run_dashboard
    run_dashboard()


if __name__ == "__main__":
    main()
