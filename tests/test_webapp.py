"""Dashboard API tests for the endpoints that change or export data.
Run: python tests/test_webapp.py

A throwaway database and a fixture config; never touches jobs.db or config.json.
"""

import csv
import io
import json
import tempfile
from pathlib import Path

from support import check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import cli, webapp  # noqa: E402
from jobagent.db import Database  # noqa: E402


CONFIG = {
    "titles": {"include": ["analyst"], "exclude": []},
    "keywords": {"boost": {}, "block": []},
    "companies": {"exclude": []},
    "locations": {"united_states_only": False, "unknown_ok": True,
                  "local_cities": ["Chicago"]},
    "min_score": 5,
}


def sandbox(fn):
    def run():
        real_db, real_cfg = webapp.Database, webapp.cli.load_config
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.db"
            webapp.Database = lambda *a, **k: Database(path)
            webapp.cli.load_config = lambda *a, **k: CONFIG
            try:
                fn(webapp.app.test_client())
            finally:
                webapp.Database, webapp.cli.load_config = real_db, real_cfg
    run.__name__ = fn.__name__
    return run


def add(client, **over):
    body = {"title": "Data Analyst", "url": "https://x.test/1", "company": "Acme",
            "location": "Remote - United States"}
    body.update(over)
    r = client.post("/api/jobs", json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()


# ---------- jobs ----------

@check
@sandbox
def adding_a_listing_scores_it_and_rejects_duplicates_and_gaps(client):
    j = add(client)
    assert j["source"] == "manual" and j["score"] > 0, j
    assert client.post("/api/jobs", json={"title": "Dup", "url": "https://x.test/1"}).status_code == 409
    assert client.post("/api/jobs", json={"url": "https://x.test/2"}).status_code == 400
    assert client.post("/api/jobs", json={"title": "No URL"}).status_code == 400


@check
@sandbox
def status_changes_are_validated_and_stamp_applied_at(client):
    jid = add(client)["id"]
    assert client.post(f"/api/jobs/{jid}/status", json={"status": "banana"}).status_code == 400
    assert client.post("/api/jobs/999/status", json={"status": "applied"}).status_code == 404
    assert client.post(f"/api/jobs/{jid}/status", json={"status": "applied"}).status_code == 200
    first = client.get(f"/api/jobs/{jid}").get_json()["applied_at"]
    assert first
    # Moving on to interviewing keeps the original application date.
    client.post(f"/api/jobs/{jid}/status", json={"status": "interviewing"})
    assert client.get(f"/api/jobs/{jid}").get_json()["applied_at"] == first


@check
@sandbox
def hiring_manager_can_be_set_and_cleared(client):
    jid = add(client)["id"]
    r = client.patch(f"/api/jobs/{jid}", json={"hiring_manager": "Sam Lee"})
    assert r.get_json()["hiring_manager"] == "Sam Lee"
    r = client.patch(f"/api/jobs/{jid}", json={"hiring_manager": ""})
    assert r.get_json()["hiring_manager"] is None
    assert client.patch("/api/jobs/999", json={}).status_code == 404


@check
@sandbox
def deleting_a_listing_removes_only_that_one(client):
    keep = add(client, url="https://x.test/keep")["id"]
    gone = add(client, url="https://x.test/gone")["id"]
    assert client.delete(f"/api/jobs/{gone}").get_json() == {"id": gone, "deleted": True}
    assert client.get(f"/api/jobs/{gone}").status_code == 404
    assert client.get(f"/api/jobs/{keep}").status_code == 200
    assert client.delete(f"/api/jobs/{gone}").status_code == 404


@check
@sandbox
def job_list_filters_by_status_and_search(client):
    a = add(client, url="https://x.test/a", title="Data Analyst", company="Acme")["id"]
    add(client, url="https://x.test/b", title="Ops Analyst", company="Globex")
    client.post(f"/api/jobs/{a}/status", json={"status": "shortlist"})
    ids = lambda q: [j["id"] for j in client.get("/api/jobs?" + q).get_json()]
    assert ids("status=shortlist") == [a]
    assert ids("q=acme") == [a]
    assert len(ids("")) == 2
    opts = client.get("/api/jobs/filter-options").get_json()
    assert opts["company"] == ["Acme", "Globex"], opts


@check
@sandbox
def missing_config_is_a_clean_error_not_a_crash(client):
    def boom(*a, **k):
        raise SystemExit("missing config.json")
    webapp.cli.load_config = boom
    r = client.post("/api/jobs", json={"title": "X", "url": "https://x.test/x"})
    assert r.status_code == 400 and "Finish setting up first" in r.get_json()["error"]


# ---------- contacts ----------

@check
@sandbox
def contacts_add_update_list_delete(client):
    assert client.post("/api/contacts", json={"name": "No Company"}).status_code == 400
    r = client.post("/api/contacts", json={"company": "Acme", "name": "Sam Lee",
                                           "channel": "email"})
    assert r.status_code == 201
    cid = r.get_json()["id"]
    assert r.get_json()["contacted_at"], "contact date defaults to today"

    assert client.patch(f"/api/contacts/{cid}", json={}).status_code == 400
    r = client.patch(f"/api/contacts/{cid}", json={"outcome": "replied", "id": 999})
    assert r.get_json()["outcome"] == "replied" and r.get_json()["id"] == cid

    assert [c["id"] for c in client.get("/api/contacts?company=ac").get_json()] == [cid]
    assert client.get("/api/contacts?channel=phone").get_json() == []
    assert client.get("/api/contacts/filter-options").get_json() == {"channel": ["email"]}

    assert client.delete(f"/api/contacts/{cid}").status_code == 200
    assert client.get(f"/api/contacts/{cid}").status_code == 404
    assert client.delete(f"/api/contacts/{cid}").status_code == 404
    assert client.patch(f"/api/contacts/{cid}", json={"outcome": "x"}).status_code == 404


# ---------- CSV export ----------

@check
@sandbox
def export_puts_remote_and_local_first_and_honours_filters(client):
    far = add(client, url="https://x.test/far", title="Data Analyst", location="Boise, ID")["id"]
    local = add(client, url="https://x.test/local", title="Analyst", location="Chicago, IL")["id"]
    remote = add(client, url="https://x.test/remote", title="Analyst",
                 location="Remote - United States")["id"]
    r = client.get("/api/export.csv")
    assert r.mimetype == "text/csv"
    assert "attachment" in r.headers["Content-Disposition"]
    rows = list(csv.DictReader(io.StringIO(r.get_data(as_text=True))))
    assert [int(row["id"]) for row in rows][-1] == far, "non-local, non-remote row sorts last"
    assert {int(rows[0]["id"]), int(rows[1]["id"])} == {local, remote}
    assert rows[0]["apply_url"].startswith("https://x.test/")

    client.post(f"/api/jobs/{far}/status", json={"status": "ignored"})
    rows = list(csv.DictReader(io.StringIO(
        client.get("/api/export.csv?status=ignored").get_data(as_text=True))))
    assert [int(row["id"]) for row in rows] == [far]


# ---------- pipeline actions ----------

@check
def action_buttons_run_the_cli_and_report_failures():
    calls = []

    def fake_run(*args, timeout=120):
        calls.append(args)
        return {"ok": True, "returncode": 0, "stdout": "done", "stderr": ""}
    real, real_config = webapp._run_cli, cli.CONFIG_PATH
    webapp._run_cli = fake_run
    cli.CONFIG_PATH = Path(__file__)  # any existing file: "settings saved"
    try:
        client = webapp.app.test_client()
        for name in ("ingest", "rescore", "digest"):
            assert client.post(f"/api/actions/{name}").get_json()["ok"] is True
        assert client.post("/api/actions/schedule", json={"state": "maybe"}).status_code == 400
        client.post("/api/actions/schedule", json={"state": "on"})
        client.get("/api/actions/schedule")
    finally:
        webapp._run_cli, cli.CONFIG_PATH = real, real_config
    assert calls == [("ingest", "--json"), ("rescore", "--json"), ("digest", "--json"),
                     ("schedule", "on", "--json"), ("schedule", "status", "--json")], calls

    # The real runner never raises: a failing command comes back as ok=False
    # with an error code the dashboard can word.
    result = webapp._run_cli("no-such-command", timeout=60)
    assert result["ok"] is False and result["returncode"] != 0 and result["error"] == "failed"

    # A command's closing JSON line becomes "result".
    result = webapp._run_cli("schedule", "maybe", timeout=60)  # argparse error, no JSON
    assert "result" not in result
    real_config = cli.CONFIG_PATH
    cli.CONFIG_PATH = Path(tempfile.gettempdir()) / "no-such-job-agent-config.json"
    try:
        assert client.post("/api/actions/ingest").get_json() == {"ok": False, "error": "not_configured"}
    finally:
        cli.CONFIG_PATH = real_config


@check
def ingest_reports_counts_and_unreachable_boards_as_json():
    import io
    from contextlib import redirect_stdout

    def fake_fetch_all(config, only=None):
        yield "greenhouse:acme", [{"source": "greenhouse:acme", "external_id": "1", "title": "Analyst",
                                   "company": "Acme", "location": "Remote", "url": "https://example.com/1",
                                   "description": "", "posted_at": None}], None
        yield "lever:gone", [], RuntimeError("404")
    real = cli.sources.fetch_all, cli.Database, cli.load_config
    with tempfile.TemporaryDirectory() as tmp:
        cli.sources.fetch_all = fake_fetch_all
        cli.Database = lambda *a, **k: Database(Path(tmp) / "t.db")
        cli.load_config = lambda *a, **k: CONFIG
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                cli.cmd_ingest(type("A", (), {"source": None, "json": True})())
        finally:
            cli.sources.fetch_all, cli.Database, cli.load_config = real
    result = json.loads(buf.getvalue().strip().splitlines()[-1])
    assert result["new"] == 1 and result["seen"] == 1 and result["failed"] == ["lever:gone"], result


# ---------- pipeline tracking ----------

@check
@sandbox
def status_changes_and_notes_build_a_timeline(client):
    jid = add(client)["id"]
    client.post(f"/api/jobs/{jid}/status", json={"status": "applied"})
    client.post(f"/api/jobs/{jid}/status", json={"status": "applied"})  # no change, no entry
    r = client.post(f"/api/jobs/{jid}/notes", json={"text": "Recruiter call Tuesday"})
    assert r.status_code == 201
    note_id = r.get_json()["id"]
    assert client.post(f"/api/jobs/{jid}/notes", json={"text": "  "}).status_code == 400
    assert client.post("/api/jobs/999/notes", json={"text": "x"}).status_code == 404
    events = client.get(f"/api/jobs/{jid}/timeline").get_json()
    assert [(e["kind"], e["text"]) for e in events] == [
        ("note", "Recruiter call Tuesday"), ("status", "applied")], events
    # Status history can't be deleted, notes can.
    status_id = events[1]["id"]
    assert client.delete(f"/api/jobs/{jid}/notes/{status_id}").status_code == 404
    assert client.delete(f"/api/jobs/{jid}/notes/{note_id}").status_code == 200
    assert len(client.get(f"/api/jobs/{jid}/timeline").get_json()) == 1
    # Deleting the listing deletes its history too.
    client.delete(f"/api/jobs/{jid}")
    assert client.get(f"/api/jobs/{jid}/timeline").status_code == 404


@check
@sandbox
def next_step_is_validated_and_flagged_on_the_board(client):
    from datetime import date, timedelta
    jid = add(client)["id"]
    client.post(f"/api/jobs/{jid}/status", json={"status": "interviewing"})
    assert client.patch(f"/api/jobs/{jid}", json={"next_step_at": "12/31/2026"}).status_code == 400
    assert client.patch(f"/api/jobs/{jid}", json={"next_step": "x" * 201}).status_code == 400
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    j = client.patch(f"/api/jobs/{jid}", json={"next_step": "Panel interview", "next_step_at": tomorrow}).get_json()
    assert j["next_step"] == "Panel interview" and j["next_step_at"] == tomorrow
    card = client.get("/api/pipeline").get_json()["jobs"][0]
    assert card["next_step_due"] == "soon", card
    j = client.patch(f"/api/jobs/{jid}", json={"next_step": "", "next_step_at": ""}).get_json()
    assert j["next_step"] is None and j["next_step_at"] is None
    assert webapp._next_step_due("2026-01-01", date(2026, 1, 2)) == "overdue"
    assert webapp._next_step_due("2026-01-02", date(2026, 1, 2)) == "today"
    assert webapp._next_step_due("2026-01-10", date(2026, 1, 2)) is None


@check
@sandbox
def funnel_counts_interviews_that_ended_in_rejection(client):
    a = add(client, url="https://x.test/a")["id"]
    b = add(client, url="https://x.test/b")["id"]
    add(client, url="https://x.test/c")  # never applied: not counted
    for status in ("applied", "interviewing", "rejected"):
        client.post(f"/api/jobs/{a}/status", json={"status": status})
    client.post(f"/api/jobs/{b}/status", json={"status": "applied"})
    data = client.get("/api/pipeline/funnel").get_json()
    assert data["total"] == [{"name": "All applications", "applied": 2, "interviewed": 1, "offers": 0}], data
    assert data["by_source"][0]["name"] == "manual" and data["by_source"][0]["applied"] == 2
    assert sum(g["applied"] for g in data["by_score"]) == 2


# ---------- reread before applying ----------

JD_A = ("We need a support lead. You will run a team of 5 agents. Experience with Zendesk is required. "
        "You will report weekly metrics to the director.")
JD_B = ("We need a support lead. You will run a team of 5 agents. Experience with Salesforce is required. "
        "You will report weekly metrics to the director.")


@check
@sandbox
def apply_needs_a_reread_and_points_out_differences(client):
    old = client.post("/api/jobs", json={"title": "Support Lead", "company": "Acme",
                                         "url": "https://x.test/a", "description": JD_B}).get_json()["id"]
    client.post(f"/api/jobs/{old}/status", json={"status": "applied"})
    new = client.post("/api/jobs", json={"title": "Support Lead", "company": "Other Co",
                                         "url": "https://x.test/b", "description": JD_A}).get_json()["id"]

    r = client.get(f"/api/jobs/{new}/reread").get_json()
    assert r["description"] == JD_A and [s["id"] for s in r["similar"]] == [old], r
    assert r["similar"][0]["only_here"] == ["Experience with Zendesk is required."], r["similar"]

    launched = []
    real = webapp.subprocess.Popen
    webapp.subprocess.Popen = lambda *a, **k: launched.append(a)
    try:
        r = client.post(f"/api/jobs/{new}/apply")
        assert r.status_code == 400 and r.get_json()["needs_reread"] is True and not launched
        r = client.post(f"/api/jobs/{new}/apply", json={"reread": True})
        assert r.status_code == 200 and len(launched) == 1, r.get_json()
    finally:
        webapp.subprocess.Popen = real
    notes = client.get(f"/api/jobs/{new}/timeline").get_json()
    assert any("Reread the job description" in (n.get("text") or n.get("note") or "") for n in notes), notes


if __name__ == "__main__":
    main()
