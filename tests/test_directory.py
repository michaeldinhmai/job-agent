"""The company directory: reading board names off job-site URLs, the shipped
list vs a refreshed one, and the background refresh behind Settings. No
network: Common Crawl is a stand-in.
Run: python tests/test_directory.py
"""

import json

import httpx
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
        ("icims", "https://careers-contoso.icims.com/jobs/1234/data-analyst/job", "careers-contoso"),
        ("icims", "https://www.icims.com/products", None),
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


@check
def sweep_saves_companies_hiring_for_the_titles():
    jobs = {"https://boards-api.greenhouse.io/v1/boards/contoso/jobs":
                {"jobs": [{"title": "Data Analyst, Columbus"}]},
            "https://boards-api.greenhouse.io/v1/boards/fabrikam/jobs":
                {"jobs": [{"title": "Senior Data Analyst Intern"}, {"title": "Accountant"}]},
            "https://api.lever.co/v0/postings/northwind?mode=json": [{"text": "Data Analyst"}]}

    class Answer:
        def __init__(self, url):
            self.status_code = 200 if url in jobs else 404
            self.url = url

        def json(self):
            return jobs[self.url]

    class Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def get(self, url, **kw):
            return Answer(url)

    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "config.json"
        config.write_text(json.dumps({
            "titles": {"include": ["data analyst"], "exclude": ["intern"]},
            "sources": {"lever": ["northwind"], "greenhouse": [], "off": ["greenhouse", "ashby"]}}))
        real = _swap(SWEEP_FILE=Path(tmp) / "sweep.json", load=lambda: {"boards": {
            "greenhouse": ["contoso", "fabrikam", "tailspin"], "lever": ["northwind"], "ashby": []}})
        real_client = directory.httpx.Client
        directory.httpx.Client = Client
        said = []
        try:
            result = directory.sweep(config, progress=said.append)
        finally:
            directory.httpx.Client = real_client
            _swap(**real)
        assert result == {"checked": 3, "added": {"greenhouse": ["contoso"]}}, result
        saved = json.loads(config.read_text())["sources"]
        assert saved["greenhouse"] == ["contoso"] and saved["lever"] == ["northwind"]
        assert saved["off"] == ["ashby"], "a site that gains companies is switched back on"
        assert json.loads((Path(tmp) / "sweep.json").read_text())["added"] == 1
        assert said[-1] == "3 of 3 companies checked, 1 hiring for your titles"

        icims = {"careers-tailspin": '<a href="https://careers-tailspin.icims.com/jobs/7/data-analyst/job" '
                                     'title="7 - Data Analyst">',
                 "careers-fabrikam": '<a href="https://careers-fabrikam.icims.com/jobs/8/accountant/job" '
                                     'title="8 - Accountant">'}

        def portal(request):
            return httpx.Response(200, text=icims.get(request.url.host.split(".")[0], ""))

        config.write_text(json.dumps({"titles": {"include": ["data analyst"]}, "sources": {}}))
        real = _swap(SWEEP_FILE=Path(tmp) / "sweep.json",
                     load=lambda: {"boards": {"icims": ["careers-tailspin", "careers-fabrikam"]}})
        directory.httpx.Client = lambda **kw: real_client(transport=httpx.MockTransport(portal), **kw)
        try:
            result = directory.sweep(config, progress=said.append)
        finally:
            directory.httpx.Client = real_client
            _swap(**real)
        assert result == {"checked": 2, "added": {"icims": ["careers-tailspin"]}}, result

        config.write_text(json.dumps({"titles": {}}))
        try:
            directory.sweep(config)
            assert False, "no titles, no sweep"
        except ValueError:
            pass


if __name__ == "__main__":
    main()
