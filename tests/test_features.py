"""Tests for the pipeline board, keyword suggestions and board finder.
Run: python tests/test_features.py

Hermetic: a throwaway database in a temp dir and an httpx MockTransport, so
no real jobs.db, config file or network is touched.
"""

import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from support import check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import matcher, sources, webapp  # noqa: E402
from jobagent.db import Database  # noqa: E402



def temp_db(fn):
    def run():
        real = webapp.Database
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.db"
            webapp.Database = lambda *a, **k: Database(path)
            try:
                fn(path)
            finally:
                webapp.Database = real
    run.__name__ = fn.__name__
    return run


def add_job(d, title, status, applied_days_ago=None):
    job_id = d.jobs.upsert({"source": "manual", "company": "Acme", "title": title,
                            "location": None, "url": f"https://x.test/{title}/{status}",
                            "description": "", "posted_at": None})
    d.jobs.set_status(job_id, status)
    if applied_days_ago is not None:
        when = datetime.now(timezone.utc) - timedelta(days=applied_days_ago)
        d.conn.execute("UPDATE jobs SET applied_at = ? WHERE id = ?",
                       (when.isoformat(timespec="seconds"), job_id))
        d.conn.execute("UPDATE job_events SET at = ? WHERE job_id = ?",
                       (when.isoformat(timespec="seconds"), job_id))
    return job_id


# ---------- pipeline board ----------

@check
@temp_db
def pipeline_shows_engaged_jobs_and_flags_stale_applications(path):
    with Database(path) as d:
        add_job(d, "Old Application", "applied", applied_days_ago=20)
        add_job(d, "Fresh Application", "applied", applied_days_ago=2)
        add_job(d, "Phone Screen", "interviewing", applied_days_ago=30)
        add_job(d, "Not Interested", "ignored")
        add_job(d, "Untouched", "new")
        d.commit()
    data = webapp.app.test_client().get("/api/pipeline").get_json()
    assert data["columns"] == ["shortlist", "applied", "interviewing", "offer", "rejected"]
    by_title = {j["title"]: j for j in data["jobs"]}
    assert set(by_title) == {"Old Application", "Fresh Application", "Phone Screen"}, by_title
    assert by_title["Old Application"]["follow_up"] is True
    assert by_title["Fresh Application"]["follow_up"] is False
    assert by_title["Phone Screen"]["follow_up"] is True, "a quiet interview nags too"
    assert "description" not in by_title["Old Application"]


@check
@temp_db
def new_statuses_are_accepted_and_bypass_the_score_filter(path):
    with Database(path) as d:
        job_id = add_job(d, "Low Score Role", "new")
        d.commit()
    client = webapp.app.test_client()
    for status in ("interviewing", "offer"):
        r = client.post(f"/api/jobs/{job_id}/status", json={"status": status})
        assert r.status_code == 200, r.get_json()
        rows = client.get("/api/jobs?min_score=50").get_json()
        assert [j["id"] for j in rows] == [job_id], f"{status} listing hidden by score filter"


# ---------- keyword suggestions ----------

@check
def suggestions_demote_ignored_terms_and_boost_kept_ones():
    rows = ([("ignored", f"Account Executive {i}") for i in range(4)]
            + [("applied", f"Data Analyst {i}") for i in range(3)]
            + [("shortlist", "Account Manager")]
            + [("rejected", "Data Analyst Lead")] * 5)  # employer rejections are not feedback
    got = {s["term"]: (s["suggested"], s["kept"], s["ignored"])
           for s in matcher.suggest_weights(rows, {"analyst": 1})}
    # "account": ignored 4x vs kept 1x still clears the 4:1 bar.
    # "analyst" is already boosted, so no suggestion. "data analyst" and
    # "account executive" share counts with one of their words, so dropped.
    assert got == {"executive": (-2, 0, 4), "account": (-2, 1, 4), "data": (2, 3, 0)}, got


@check
def suggestions_need_enough_evidence():
    rows = [("ignored", "Sales Rep"), ("ignored", "Sales Lead")]
    assert matcher.suggest_weights(rows, {}) == []


@check
@temp_db
def suggestions_endpoint_reads_triage_from_db(path):
    with Database(path) as d:
        for i in range(3):
            add_job(d, f"Courier {i}", "ignored")
        d.commit()
    real = webapp._load_settings_file
    webapp._load_settings_file = lambda which: ({"keywords": {"boost": {}}}, True)
    try:
        data = webapp.app.test_client().get("/api/settings/suggestions").get_json()
    finally:
        webapp._load_settings_file = real
    assert data["triaged"] == 3
    assert [s["term"] for s in data["suggestions"]] == ["courier"], data


# ---------- board finder ----------

@check
def slug_candidates_are_url_safe():
    assert sources.board_slug_candidates("Acme Robotics, Inc.") == [
        "acmerobotics", "acme-robotics", "acme", "AcmeRobotics"]
    assert sources.board_slug_candidates("Inc") == ["inc", "Inc"], "lone suffix kept"
    assert sources.board_slug_candidates("../../evil.com/x?") == [
        "evilcomx", "evil-com-x", "evil", "EvilComX"]
    assert sources.board_slug_candidates("  !!  ") == []


@check
def find_boards_reports_only_boards_with_open_jobs():
    def handler(request):
        url = str(request.url)
        if url.startswith("https://boards-api.greenhouse.io/v1/boards/acmerobotics/"):
            return httpx.Response(200, json={"jobs": [{}, {}]})
        if request.url.host == "api.smartrecruiters.com":  # 200 for anything, but empty
            return httpx.Response(200, json={"totalFound": 0})
        if url.startswith("https://api.lever.co/v0/postings/acme?"):
            return httpx.Response(200, json=[{}])
        if request.url.host.endswith(".recruitee.com"):  # unknown subdomains land on an HTML page
            return httpx.Response(200, text="<html>")
        return httpx.Response(404, json={})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    got = sources.find_boards("Acme Robotics", client=client)
    assert sorted((b["ats"], b["slug"], b["jobs"]) for b in got) == [
        ("greenhouse", "acmerobotics", 2), ("lever", "acme", 1)], got


@check
def find_boards_endpoint_validates_input():
    client = webapp.app.test_client()
    assert client.get("/api/boards/find").status_code == 400
    assert client.get("/api/boards/find?company=" + "x" * 101).status_code == 400


@check
def fresh_database_survives_concurrent_first_opens():
    # The dashboard fires several requests at once on first load; each opens
    # the database and runs migrations. None may fail on a duplicate column.
    errors = []
    for _ in range(10):
        path = Path(tempfile.mkdtemp()) / "t.db"

        def open_db():
            try:
                Database(path).close()
            except Exception as e:  # noqa: BLE001 - collected and asserted below
                errors.append(repr(e))
        threads = [threading.Thread(target=open_db) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert not errors, errors[:2]


@check
def start_script_installs_only_what_changed():
    import start
    calls = []
    real = start.VENV, start.run
    with tempfile.TemporaryDirectory() as tmp:
        start.VENV = Path(tmp)
        start.run = lambda *cmd: calls.append(cmd[1:3])
        try:
            start.venv_python().parent.mkdir(parents=True)
            start.venv_python().write_text("")  # pretend the environment exists
            start.setup()
            assert ("-m", "pip") in calls and ("-m", "playwright") in calls, calls
            calls.clear()
            start.setup()  # nothing changed: nothing to do
            assert calls == [], calls
            (start.VENV / ".requirements-hash").write_text("old")
            start.setup()  # requirements.txt changed: reinstall packages only
            assert calls == [("-m", "pip")], calls
        finally:
            start.VENV, start.run = real


@check
def installed_app_keeps_data_out_of_its_install_folder():
    import os
    import subprocess
    import sys as _sys

    def root(code, **env):
        out = subprocess.run([_sys.executable, "-c", code + "from jobagent import db, cli; "
                              "print(db.ROOT); print(cli.CONFIG_PATH.parent)"],
                             capture_output=True, text=True, cwd=str(Path(__file__).resolve().parent.parent),
                             env={**os.environ, **env}, check=True).stdout.split("\n")
        assert out[0] == out[1], out  # the config file follows the data folder
        return out[0]

    repo = str(Path(__file__).resolve().parent.parent)
    clean = {"JOB_AGENT_HOME": ""}
    assert root("", **clean) == repo
    if _sys.platform == "win32":  # the installer is Windows-only
        frozen = root("import sys; sys.frozen = True; ", JOB_AGENT_HOME="", LOCALAPPDATA="C:\\Data")
        assert frozen == "C:\\Data\\job-agent", frozen
    assert root("", JOB_AGENT_HOME=repo + "-elsewhere") == repo + "-elsewhere"


if __name__ == "__main__":
    main()
