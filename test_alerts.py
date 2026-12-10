"""Job-alert email import tests. Fixtures are made-up emails in
tests/fixtures/alerts/, shaped like the real ones.
Run: python test_alerts.py
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jobagent import alerts, cli, webapp  # noqa: E402
from jobagent.db import Database  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "tests" / "fixtures" / "alerts"
CONFIG = {"titles": {"include": ["analyst", "manager"], "exclude": []},
          "keywords": {"boost": {}, "block": []}, "companies": {"exclude": []},
          "locations": {"unknown_ok": True}, "min_score": 0}
CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


def parsed(name):
    return alerts.parse_message((FIXTURES / name).read_text(encoding="utf-8"))


@check
def linkedin_eml_gives_title_company_location_and_clean_links():
    jobs = parsed("linkedin.eml")
    assert [(j["title"], j["company"], j["location"]) for j in jobs] == [
        ("Data Analyst", "Northwind Traders", "Remote"),
        ("Senior Reporting Analyst", "Contoso Health", "Chicago, IL (Hybrid)")], jobs
    assert jobs[0]["url"] == "https://www.linkedin.com/jobs/view/4011111111/"
    assert all(j["source"] == "linkedin-alert" for j in jobs)


@check
def ziprecruiter_drops_buttons_footer_and_sign_in_token():
    jobs = parsed("ziprecruiter.html")
    assert len(jobs) == 1, jobs
    j = jobs[0]
    assert (j["title"], j["company"], j["location"]) == (
        "Operations Program Manager", "Example Staffing", "Springfield, IL"), j
    assert j["url"] == "https://www.ziprecruiter.com/km/JOBTOKEN1"


@check
def ziprecruiter_plain_text_matches_its_html_version():
    assert parsed("ziprecruiter.txt") == parsed("ziprecruiter.html")


@check
def plain_text_indeed_alert():
    (j,) = parsed("indeed.txt")
    assert (j["title"], j["company"], j["location"], j["url"]) == (
        "Customer Success Manager", "Fabrikam Inc", "Austin, TX",
        "https://www.indeed.com/viewjob?jk=0123456789abcdef"), j


@check
def no_token_or_tracking_survives_in_any_url():
    for name in ("linkedin.eml", "ziprecruiter.html", "ziprecruiter.txt", "indeed.txt"):
        for j in parsed(name):
            for secret in ("SECRET", "auth_token", "contact_id", "trackingId", "midToken", "qd="):
                assert secret not in j["url"], (name, j["url"])


@check
def unknown_links_and_non_alert_mail_give_nothing():
    assert alerts.canonical_job_url("https://example.com/jobs/view/12345678") is None
    assert alerts.canonical_job_url("https://www.linkedin.com/feed/") is None
    assert alerts.canonical_job_url("https://www.ziprecruiter.com/ekm/PRIVACY") is None
    assert alerts.parse_message("Hi, lunch Tuesday? https://example.com") == []
    assert alerts.parse_message('<a href="https://www.linkedin.com/in/someone">Someone</a>') == []


@check
def lookalike_hosts_are_not_job_sites():
    for host in ("evillinkedin.com", "linkedin.com.evil.test", "notindeed.com", "xziprecruiter.com"):
        assert alerts.canonical_job_url(f"https://{host}/jobs/view/12345678/?jk=0123456789abcdef") is None, host
    assert alerts.canonical_job_url("https://linkedin.com/jobs/view/12345678/")  # bare domain is fine


@check
def hostile_input_parses_quickly():
    import time
    start = time.perf_counter()
    for body in ("x" + " " * 50_000 + "y",
                 "Title " + "http://" * 20_000,
                 "<a " * 20_000,
                 "Analyst\n<https://www.linkedin.com/jobs/view/12345678/>\nAcme" + " " * 50_000 + "\u00b7"):
        alerts.parse_message(body)
    assert time.perf_counter() - start < 3, time.perf_counter() - start


def with_db(fn):
    def run():
        real = cli.Database, cli.load_config, webapp.Database, webapp.cli.load_config
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            cli.Database = webapp.Database = lambda *a, **k: Database(db)
            cli.load_config = webapp.cli.load_config = lambda *a, **k: CONFIG
            try:
                fn(Path(tmp))
            finally:
                cli.Database, cli.load_config, webapp.Database, webapp.cli.load_config = real
    run.__name__ = fn.__name__
    return run


@check
@with_db
def cli_imports_once_and_exits_2_when_nothing_recognised(tmp):
    import contextlib
    import io

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cli.main(["import-email", "--json", str(FIXTURES / "linkedin.eml")])
    (r,) = json.loads(out.getvalue())
    assert (r["found"], r["added"], r["duplicates"]) == (2, 2, 0), r
    assert r["listings"][0]["score"] > 0  # "analyst" is a target title

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cli.main(["import-email", "--json", str(FIXTURES / "linkedin.eml")])
    assert json.loads(out.getvalue())[0]["duplicates"] == 2

    junk = tmp / "junk.txt"
    junk.write_text("nothing to see", encoding="utf-8")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main(["import-email", str(junk)])
    except SystemExit as e:
        assert e.code == 2
    else:
        raise AssertionError("expected exit code 2")


@check
@with_db
def dashboard_import_endpoint(tmp):
    client = webapp.app.test_client()
    emails = [(FIXTURES / n).read_text(encoding="utf-8") for n in ("ziprecruiter.html", "indeed.txt")]
    r = client.post("/api/import-email", json={"emails": emails})
    assert r.status_code == 200, r.get_json()
    assert [x["added"] for x in r.get_json()] == [1, 1]
    assert client.post("/api/import-email", json={"emails": []}).status_code == 400
    assert client.post("/api/import-email", json={"emails": [1]}).status_code == 400
    jobs = client.get("/api/jobs?min_score=-5").get_json()
    assert {j["source"] for j in jobs} == {"ziprecruiter-alert", "indeed-alert"}, jobs


def main():
    failures = 0
    for fn in CHECKS:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - report, don't mask
            failures += 1
            print(f"FAIL {fn.__name__}\n       {type(exc).__name__}: {exc}")
        else:
            print(f"ok   {fn.__name__}")
    print("\nall passed" if not failures else f"\n{failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
