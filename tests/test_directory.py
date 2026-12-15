"""The company directory: reading board names off job-site URLs, the shipped
list vs a refreshed one, and the background refresh behind Settings. No
network: Common Crawl is a stand-in.
Run: python tests/test_directory.py
"""

import json
import tempfile
import time
from pathlib import Path

from support import check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import directory, webapp  # noqa: E402


@check
def board_names_come_off_each_job_sites_urls():
    cases = [
        ("greenhouse", "https://boards.greenhouse.io/contoso/jobs/123", "contoso"),
        ("greenhouse", "https://job-boards.greenhouse.io/fabrikam", "fabrikam"),
        ("greenhouse", "https://boards.greenhouse.io/embed/job_board?for=northwind", "northwind"),
        ("greenhouse", "https://boards.greenhouse.io/embed/job_app?token=1", None),
        ("lever", "https://jobs.lever.co/tailspin/abc-123/apply", "tailspin"),
        ("ashby", "https://jobs.ashbyhq.com/Contoso-Labs/xyz", "Contoso-Labs"),
        ("smartrecruiters", "https://jobs.smartrecruiters.com/FabrikamInc/744", "FabrikamInc"),
        ("workable", "https://apply.workable.com/northwind/j/ABC/", "northwind"),
        ("workable", "https://apply.workable.com/api/v1/x", None),
        ("recruitee", "https://tailspin.recruitee.com/o/engineer", "tailspin"),
        ("recruitee", "https://www.recruitee.com/", None),
        ("lever", "https://jobs.lever.co/bad%20name", None),
    ]
    for ats, url, want in cases:
        got = directory.board_from_url(ats, url)
        assert got == want, (ats, url, got)


def _swap(**files):
    real = {k: getattr(directory, k) for k in files}
    for k, v in files.items():
        setattr(directory, k, v)
    return real


@check
def a_refreshed_list_wins_over_the_shipped_one():
    with tempfile.TemporaryDirectory() as tmp:
        shipped, mine = Path(tmp) / "shipped.json", Path(tmp) / "mine.json"
        real = _swap(BUNDLED=shipped, USER_FILE=mine)
        try:
            assert directory.load()["source"] is None
            shipped.write_text(json.dumps({"built": "2026-01-01", "boards": {"lever": ["contoso"]}}))
            d = directory.load()
            assert d["source"] == "shipped" and d["boards"]["lever"] == ["contoso"] and d["boards"]["ashby"] == []
            mine.write_text(json.dumps({"built": "2026-02-01", "boards": {"lever": ["fabrikam"]}}))
            assert directory.load()["boards"]["lever"] == ["fabrikam"]
        finally:
            _swap(**real)


@check
def refresh_adds_to_the_list_and_never_shrinks_it():
    pages = {"jobs.lever.co/*": ["https://jobs.lever.co/northwind/1", "https://jobs.lever.co/Northwind/2"],
             "jobs.ashbyhq.com/*": ["https://jobs.ashbyhq.com/tailspin"]}

    class Answer:
        def json(self):
            return [{"id": "CC-TEST-1"}]

    with tempfile.TemporaryDirectory() as tmp:
        shipped, mine = Path(tmp) / "shipped.json", Path(tmp) / "mine.json"
        shipped.write_text(json.dumps({"built": "2026-01-01", "boards": {"lever": ["contoso"]}}))
        real = _swap(BUNDLED=shipped, USER_FILE=mine,
                     _get=lambda client, url, params, tries=6: Answer(),
                     _pages=lambda client, crawl, query: 1,
                     _urls=lambda client, crawl, query, on_page=None: iter(pages.get(query, [])))
        said = []
        try:
            data = directory.refresh(progress=said.append)
        finally:
            _swap(**real)
        assert data["crawls"] == ["CC-TEST-1"]
        assert data["boards"]["lever"] == ["contoso", "northwind"], data["boards"]["lever"]
        assert data["boards"]["ashby"] == ["tailspin"]
        assert json.loads(mine.read_text())["boards"] == data["boards"], "written to the user's folder"
        assert "lever: 2 companies" in said


@check
def settings_runs_a_refresh_in_the_background():
    started = []

    def fake_refresh(progress=print, **kw):
        started.append(1)
        progress("lever: 5 companies")
        time.sleep(0.3)

    real = directory.refresh, directory.load
    directory.refresh = fake_refresh
    directory.load = lambda: {"built": "2026-01-01", "source": "shipped",
                              "boards": {"lever": ["contoso", "fabrikam"], "ashby": []}}
    client = webapp.app.test_client()
    try:
        assert client.get("/api/directory").get_json()["counts"] == {"lever": 2, "ashby": 0}
        assert client.post("/api/directory/refresh").status_code == 202
        again = client.post("/api/directory/refresh").get_json()
        assert again.get("already_running"), "a second click doesn't start a second refresh"
        assert client.get("/api/directory").get_json()["running"] is True
        for _ in range(50):
            if not client.get("/api/directory").get_json()["running"]:
                break
            time.sleep(0.05)
        assert client.get("/api/directory").get_json()["running"] is False
        assert started == [1]
    finally:
        directory.refresh, directory.load = real


if __name__ == "__main__":
    main()
