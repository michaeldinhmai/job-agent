"""Build the Windows app: a job-agent folder with job-agent.exe and
everything it needs, Python included. installer/job-agent.iss then wraps it
into job-agent-setup.exe. The release workflow runs both; to build locally:

    pip install -r requirements.txt pyinstaller
    python installer/build.py          # -> dist/job-agent/job-agent.exe
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEP = ";" if sys.platform == "win32" else ":"


def main() -> int:
    data = [(ROOT / "jobagent" / "static", "jobagent/static")]
    data += [(ROOT / "docs" / "FAQ.md", "docs")]  # the Help tab
    data += [(ROOT / "jobagent" / "data", "jobagent/data")]  # the shipped company list
    data += [(ROOT / f"{name}.example.json", ".") for name in ("config", "profile", "variants")]
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--name", "job-agent", "--console",
           "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build" / "pyinstaller"),
           "--specpath", str(ROOT / "build"),
           # Commands import their modules lazily; bundle all of them.
           "--collect-submodules", "jobagent",
           "--collect-data", "docx",           # python-docx's blank document template
           "--collect-all", "playwright",      # its driver, used to pre-fill applications
           "--collect-submodules", "keyring.backends",
           "--collect-submodules", "mcp"]           # `job-agent.exe mcp`, the MCP server
    for src, dest in data:
        cmd += ["--add-data", f"{src}{SEP}{dest}"]
    cmd.append(str(ROOT / "installer" / "job_agent_app.py"))
    return subprocess.call(cmd, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
