"""How an MCP app (Claude Desktop, Claude Code, ...) starts job-agent's MCP
server on this computer, and an optional one-click "add to Claude Desktop".

The server is started by the app itself (`job-agent.exe mcp`, or this
Python with `-m jobagent mcp`), so nothing extra runs in the background and
the dashboard keeps working as before. Both use the same data folder.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path

from .db import BUNDLE, ROOT

NAME = "job-agent"


def server_entry() -> dict:
    """The "mcpServers" entry for this install."""
    if getattr(sys, "frozen", False):  # the Windows installer's job-agent.exe
        entry = {"command": sys.executable, "args": ["mcp"]}
    else:
        entry = {"command": sys.executable, "args": ["-m", "jobagent", "mcp"],
                 "env": {"PYTHONPATH": str(BUNDLE)}}
    if os.environ.get("JOB_AGENT_HOME"):
        entry.setdefault("env", {})["JOB_AGENT_HOME"] = str(ROOT)
    return entry


def snippet() -> dict:
    return {"mcpServers": {NAME: server_entry()}}


def claude_code_command() -> str:
    e = server_entry()
    env = " ".join(f"-e {k}={shlex.quote(v)}" for k, v in e.get("env", {}).items())
    parts = ["claude", "mcp", "add", "--scope", "user", env, NAME, "--", shlex.quote(e["command"]),
             *map(shlex.quote, e["args"])]
    return " ".join(p for p in parts if p)


def desktop_config_path() -> Path | None:
    """Claude Desktop's config file on this computer: an existing one first
    (the Microsoft Store version keeps it elsewhere), else where it goes."""
    home = Path.home()
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        candidates = [appdata / "Claude", *sorted((local / "Packages").glob("Claude_*/LocalCache/Roaming/Claude"))]
    elif sys.platform == "darwin":
        candidates = [home / "Library" / "Application Support" / "Claude"]
    else:
        return None  # no Claude Desktop for Linux
    files = [c / "claude_desktop_config.json" for c in candidates]
    return next((f for f in files if f.exists()), files[0])


def desktop_status() -> dict:
    path = desktop_config_path()
    added = False
    if path and path.exists():
        try:
            added = NAME in (json.loads(path.read_text(encoding="utf-8")).get("mcpServers") or {})
        except (ValueError, AttributeError, OSError):
            pass
    return {"path": str(path) if path else None, "installed": bool(path and path.parent.exists()),
            "added": added}


class SetupError(Exception):
    pass


def add_to_desktop() -> Path:
    """Add (or update) job-agent in Claude Desktop's config, keeping every
    other setting and server. The old file is kept next to it as .bak."""
    path = desktop_config_path()
    if not path:
        raise SetupError("Claude Desktop isn't available on this system. Use the settings below with your MCP app.")
    if not path.parent.exists():
        raise SetupError("Claude Desktop doesn't seem to be installed. Install it from claude.ai/download, open it once, then try again.")
    data = {}
    if path.exists():
        text = path.read_text(encoding="utf-8")
        try:
            data = json.loads(text) if text.strip() else {}
        except ValueError:
            raise SetupError(f"Claude Desktop's settings file isn't valid JSON, so it was left alone: {path}") from None
        if not isinstance(data, dict):
            raise SetupError(f"Claude Desktop's settings file has an unexpected shape, so it was left alone: {path}")
        path.with_name(path.name + ".bak").write_text(text, encoding="utf-8")
    servers = data.get("mcpServers") if isinstance(data.get("mcpServers"), dict) else {}
    data["mcpServers"] = {**servers, NAME: server_entry()}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path
