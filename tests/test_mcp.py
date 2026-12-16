"""job-agent's MCP server: started the way Claude Desktop starts it (stdio),
on its own data folder, next to the dashboard. Also the Claude Desktop setup
helper. No network.
Run: python tests/test_mcp.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from support import ROOT, check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import mcp_setup, webapp  # noqa: E402

EXPECTED_TOOLS = {"search_jobs", "get_job", "whats_waiting", "pipeline", "search_settings", "set_job_status",
                  "add_note", "set_next_step", "resolve_email_update", "add_job", "find_new_jobs", "check_email",
                  "check_companies", "add_companies", "company_list",
                  "search_all_companies"}


class Server:
    """`python -m jobagent mcp` over stdio, like an MCP app runs it."""

    def __init__(self, home: Path):
        env = {**os.environ, "JOB_AGENT_HOME": str(home), "PYTHONPATH": str(ROOT)}
        self.p = subprocess.Popen([sys.executable, "-m", "jobagent", "mcp"], cwd=str(home), env=env, text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.next_id = 0

    def request(self, method, params=None):
        self.next_id += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.next_id, "method": method,
                                       "params": params or {}}) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        msg = json.loads(line)  # every stdout line must be protocol, nothing else
        assert msg.get("id") == self.next_id, msg
        return msg

    def call(self, name, **arguments):
        r = self.request("tools/call", {"name": name, "arguments": arguments})["result"]
        if r["isError"]:
            return True, r["content"][0]["text"]
        data = r.get("structuredContent")
        if data is not None:  # lists come wrapped as {"result": [...]}
            return False, data["result"] if set(data) == {"result"} else data
        return False, json.loads(r["content"][0]["text"])

    def close(self):
        self.p.stdin.close()
        self.p.wait(15)


@check
def the_server_speaks_mcp_over_stdio_and_shares_the_dashboards_data():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        for name in ("config", "profile"):
            shutil.copy(ROOT / f"{name}.example.json", home / f"{name}.json")
        s = Server(home)
        try:
            init = s.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "test", "version": "1"}})
            assert init["result"]["serverInfo"]["name"] == "job-agent", init
            s.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
            tools = {t["name"]: t for t in s.request("tools/list")["result"]["tools"]}
            assert set(tools) == EXPECTED_TOOLS, set(tools) ^ EXPECTED_TOOLS
            assert not any(w in n for n in tools for w in ("apply", "delete", "password", "key")), tools
            assert tools["search_jobs"]["annotations"]["readOnlyHint"] is True

            err, job = s.call("add_job", title="Support Lead", url="https://example.test/1", company="Contoso Demo",
                              description="Travel up to 10% to customer sites.")
            assert not err and job["id"] == 1, job
            err, msg = s.call("set_job_status", job_id=99, status="applied")
            assert err and "no listing with id 99" in msg, msg
            assert s.call("set_job_status", job_id=1, status="applied")[1]["status"] == "applied"
            assert not s.call("add_note", job_id=1, text="Followed up with the recruiter")[0]
            err, msg = s.call("set_next_step", job_id=1, next_step="Phone screen", date="next week")
            assert err and "2027-01-31" in msg
            assert not s.call("set_next_step", job_id=1, next_step="Phone screen", date="2999-01-05")[0]

            err, job = s.call("get_job", job_id=1)
            assert job["status"] == "applied" and job["next_step"] == "Phone screen", job
            assert job["facts"] == [{"label": "Travel", "value": "Up to 10%", "quote": "Travel up to 10% to customer sites."}]
            assert any(e["text"] == "Followed up with the recruiter" for e in job["history"])
            assert [j["id"] for j in s.call("search_jobs", status="applied")[1]] == [1]
            assert s.call("pipeline")[1]["counts"]["applied"] == 1

            err, msg = s.call("add_companies", boards=[{"ats": "evil.example/x", "slug": "a"}])
            assert err and "not a board" in msg
            cfg = json.loads((home / "config.json").read_text(encoding="utf-8"))
            cfg.setdefault("sources", {})["off"] = ["greenhouse", "lever"]
            (home / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
            err, r = s.call("add_companies", boards=[{"ats": "greenhouse", "slug": "contoso"}])
            assert r == {"added": ["greenhouse:contoso"]}, r
            got = s.call("search_settings")[1]
            assert "contoso" in got["boards"]["greenhouse"] and "off" not in got["boards"], got
            assert got["job_sites_off"] == ["lever"], "adding a company switches its job site back on"
        finally:
            s.close()
        # The dashboard reads the very same data.
        assert "contoso" in json.loads((home / "config.json").read_text(encoding="utf-8"))["sources"]["greenhouse"]


@check
def check_companies_tool_skips_companies_the_user_hides():
    from jobagent import mcp_server, sources
    real = sources.find_boards, webapp.cli.load_config
    sources.find_boards = lambda name, client=None, titles=None: [{"ats": "lever", "slug": name.lower(), "jobs": 3, "matching": 1}]
    webapp.cli.load_config = lambda *a, **k: {"titles": {"include": ["support"]}, "companies": {"exclude": ["Fabrikam"]}}
    try:
        r = mcp_server.check_companies(["Fabrikam", "Northwind"])
    finally:
        sources.find_boards, webapp.cli.load_config = real
    assert [c["name"] for c in r["companies"]] == ["Northwind"] and r["avoided"] == ["Fabrikam"], r


@check
def adding_to_claude_desktop_keeps_other_settings_and_a_backup():
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Path(tmp) / "Claude" / "claude_desktop_config.json"
        real = mcp_setup.desktop_config_path
        mcp_setup.desktop_config_path = lambda: cfg
        try:
            try:
                mcp_setup.add_to_desktop()
            except mcp_setup.SetupError as e:
                assert "isn't installed" in str(e) or "doesn't seem" in str(e)
            else:
                raise AssertionError("no Claude folder: should refuse")
            cfg.parent.mkdir()
            cfg.write_text('{"theme": "dark", "mcpServers": {"other": {"command": "x"}}}', encoding="utf-8")
            mcp_setup.add_to_desktop()
            data = json.loads(cfg.read_text(encoding="utf-8"))
            assert data["theme"] == "dark" and set(data["mcpServers"]) == {"other", "job-agent"}, data
            assert data["mcpServers"]["job-agent"]["args"][-1] == "mcp"
            assert "other" in cfg.with_name(cfg.name + ".bak").read_text(encoding="utf-8")
            assert mcp_setup.desktop_status()["added"] is True

            cfg.write_text("{not json", encoding="utf-8")
            try:
                mcp_setup.add_to_desktop()
            except mcp_setup.SetupError as e:
                assert "left alone" in str(e)
            else:
                raise AssertionError("broken file: should be left alone")
            assert cfg.read_text(encoding="utf-8") == "{not json"
        finally:
            mcp_setup.desktop_config_path = real


@check
def dashboard_shows_setup_for_this_install():
    r = webapp.app.test_client().get("/api/mcp").get_json()
    entry = r["snippet"]["mcpServers"]["job-agent"]
    assert r["available"] and entry["command"] == sys.executable and entry["args"] == ["-m", "jobagent", "mcp"]
    assert r["claude_code"].startswith("claude mcp add --scope user") and r["claude_code"].endswith("jobagent mcp")


if __name__ == "__main__":
    main()
