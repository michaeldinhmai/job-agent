"""Adapter normalization tests. Run: python tests/test_sources.py

sources.py is the most fragile code here: eleven integrations, each parsing a
third-party response shape nobody controls. Every quirk asserted below was
found by running against a live API and getting it wrong first — they're
regression tests for real bugs, not hypotheticals.

Fixtures under tests/fixtures/ are trimmed real responses, served through an
httpx MockTransport, so this suite is hermetic: no network, same result in CI.
"""

import json

import httpx

from support import FIXTURES, check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import salary as sal  # noqa: E402
from jobagent import sources  # noqa: E402
from jobagent import locations as geo  # noqa: E402

FIX = FIXTURES
REQUIRED = {"source", "company", "title", "location", "url", "description", "posted_at"}

requested: list[str] = []


def load(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def client_for(routes: dict):
    """routes: substring of the URL -> payload (dict/list) or raw bytes."""
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested.append(url)
        for needle, payload in routes.items():
            if needle in url:
                if isinstance(payload, (bytes, bytearray)):
                    return httpx.Response(200, content=payload)
                return httpx.Response(200, json=payload)
        return httpx.Response(404, json={"error": f"unrouted {url}"})
    return httpx.Client(transport=httpx.MockTransport(handler))


def assert_schema(rows, *, want_department=True):
    assert rows, "adapter yielded nothing"
    for r in rows:
        missing = REQUIRED - set(r)
        assert not missing, f"missing keys {missing} in {r.get('title')!r}"
        assert isinstance(r["url"], str) and r["url"], "url must be a non-empty string"
        assert isinstance(r["description"], str), "description must be a string"
        if want_department:
            assert "department" in r, "ATS adapters should carry department"


# ---------- per-adapter ----------

@check("greenhouse: unescapes the HTML-escaped content field")
def _greenhouse():
    rows = list(sources.fetch_greenhouse(
        client_for({"boards-api.greenhouse.io": load("greenhouse")}), "honeycomb"))
    assert_schema(rows)
    assert all(r["source"] == "greenhouse:honeycomb" for r in rows)
    # Greenhouse double-escapes: raw content has &lt;p&gt; / &amp;. clean() must
    # unescape *and* strip tags, so no markup or entity survives to the DB.
    for r in rows:
        d = r["description"]
        assert "&lt;" not in d and "&amp;" not in d, f"entities survived: {d[:80]}"
        assert "<p>" not in d and "<div" not in d, f"tags survived: {d[:80]}"


@check("lever: converts epoch-ms createdAt to an ISO timestamp")
def _lever():
    rows = list(sources.fetch_lever(
        client_for({"api.lever.co": load("lever")}), "jumpcloud"))
    assert_schema(rows)
    stamped = [r for r in rows if r["posted_at"]]
    assert stamped, "expected at least one dated posting"
    for r in stamped:
        assert isinstance(r["posted_at"], str) and "T" in r["posted_at"], r["posted_at"]
        assert not r["posted_at"].isdigit(), "raw epoch leaked instead of ISO"


@check("ashby: falls back from descriptionPlain to descriptionHtml")
def _ashby():
    raw = load("ashby")
    for j in raw["jobs"]:
        j["descriptionPlain"] = ""          # force the fallback path
    rows = list(sources.fetch_ashby(client_for({"api.ashbyhq.com": raw}), "render"))
    assert_schema(rows)
    assert any(r["description"] for r in rows), "html fallback produced nothing"


@check("ashby: a remote posting anchored to a city is not read as on-site")
def _ashby_remote_flag():
    raw = load("ashby")
    j = raw["jobs"][0]
    j["location"] = "Charlotte"      # anchor office, not where it's worked
    j["isRemote"] = True
    j["workplaceType"] = "Remote"
    rows = list(sources.fetch_ashby(client_for({"api.ashbyhq.com": raw}), "maybern"))
    loc = rows[0]["location"]
    # locations.remote_label() only labels when city AND state are None, so
    # the anchor city has to be dropped or the recovered flag is inert.
    city, state, country = geo.parse_us_location(loc)
    assert geo.remote_label(city, state, country) is not None, (
        f"location {loc!r} still reads as on-site — the remote-or-local gate "
        "would reject a genuinely remote role")
    assert country == "United States", f"country lost: {loc!r}"


@check("ashby: workplaceType beats isRemote, which is true on hybrid roles")
def _ashby_hybrid_not_remote():
    raw = load("ashby")
    j = raw["jobs"][0]
    j["location"] = "Hybrid - US"
    j["isRemote"] = True          # Ashby really does set this on hybrid roles
    j["workplaceType"] = "Hybrid"
    rows = list(sources.fetch_ashby(client_for({"api.ashbyhq.com": raw}), "socure"))
    loc = rows[0]["location"]
    assert loc == "Hybrid - US", (
        f"hybrid role rewritten to {loc!r} — isRemote must not outrank "
        "workplaceType, or an office-bound role reads as fully remote")
    assert geo.says_onsite(loc), "the surviving text must still read as on-site"


@check("ashby: an on-site posting keeps its real location")
def _ashby_onsite_untouched():
    raw = load("ashby")
    j = raw["jobs"][0]
    j["location"] = "Charlotte"
    j["isRemote"] = False
    j["workplaceType"] = "On-site"
    rows = list(sources.fetch_ashby(client_for({"api.ashbyhq.com": raw}), "x"))
    assert rows[0]["location"] == "Charlotte", rows[0]["location"]


@check("ashby: requests compensation and feeds it to the salary parser")
def _ashby_compensation():
    requested.clear()
    raw = load("ashby")
    raw["jobs"][0]["compensation"] = {
        "scrapeableCompensationSalarySummary": "$180K - $270K"}
    rows = list(sources.fetch_ashby(client_for({"api.ashbyhq.com": raw}), "maybern"))
    assert any("includeCompensation=true" in u for u in requested), \
        "without the parameter Ashby omits the compensation object entirely"
    assert sal.parse_salary(rows[0]["description"]) == (180_000, 270_000), \
        "pay is only in `compensation`, never the description — it must be appended"


@check("smartrecruiters: follows offset pagination instead of one page")
def _smartrecruiters():
    requested.clear()

    def handler(request):
        url = str(request.url)
        requested.append(url)
        if "/postings/" in url:                      # per-posting detail
            return httpx.Response(200, json=load("smartrecruiters_detail"))
        if "offset=0" in url:
            return httpx.Response(200, json=load("smartrecruiters_page0"))
        return httpx.Response(200, json=load("smartrecruiters_page1"))

    c = httpx.Client(transport=httpx.MockTransport(handler))
    rows = list(sources.fetch_smartrecruiters(c, "AutomationAnywhere1"))
    assert_schema(rows)
    lists = [u for u in requested if "/postings?" in u]
    assert len(lists) >= 2, f"only paged once ({lists}) — a big board would truncate"
    # The description lives only on the detail endpoint.
    assert any(r["description"] for r in rows), "detail fetch produced no description"

    # With the user's titles, only matching jobs cost a detail request.
    requested.clear()
    rows = list(sources.fetch_smartrecruiters(c, "AutomationAnywhere1", ["Account Executive"]))
    details = [u for u in requested if "/postings/" in u]
    assert len(details) == 1, f"one matching title, {len(details)} detail requests"
    assert [r["title"] for r in rows if r["description"]] == [
        "Strategic Account Manager/Senior Account Executive - Seattle  (4120)"]
    assert len(rows) == 4, "non-matching jobs are still listed, just without a description"


@check("recruitee: skips unpublished offers and labels remote ones")
def _recruitee():
    raw = load("recruitee")
    raw["offers"][0]["status"] = "draft"        # must not be yielded
    draft_title = raw["offers"][0]["title"]
    raw["offers"][1]["remote"] = True
    raw["offers"][1]["country"] = "United States"
    rows = list(sources.fetch_recruitee(
        client_for({"recruitee.com": raw}), "aikidosecurity"))
    assert_schema(rows)
    assert all(r["title"] != draft_title for r in rows), "draft offer leaked through"
    assert any(r["location"].startswith("Remote - ") for r in rows)


@check("workable: requests ?details=true, without which descriptions vanish")
def _workable():
    requested.clear()
    rows = list(sources.fetch_workable(
        client_for({"apply.workable.com": load("workable")}), "vasion"))
    assert_schema(rows)
    assert any("details=true" in u for u in requested), \
        "the plain widget endpoint silently omits description entirely"
    assert any(r["description"] for r in rows)


@check("comeet: keeps multi-location variants of one req distinct")
def _comeet():
    rows = list(sources.fetch_comeet(
        client_for({"comeet.co": load("comeet")}), "wiliot", "F6.003", "tok"))
    assert_schema(rows)
    assert len(rows) >= 2, "fixture should hold two location variants"
    urls = [r["url"] for r in rows]
    assert len(set(urls)) == len(urls), (
        "variants share a url — the url-unique constraint would collapse them "
        "and silently drop every city but one")
    locs = {r["location"] for r in rows}
    assert len(locs) >= 2, f"locations should differ: {locs}"


@check("remoteok: skips the legal notice occupying index 0")
def _remoteok():
    rows = list(sources.fetch_remoteok(client_for({"remoteok.com": load("remoteok")})))
    assert_schema(rows, want_department=False)
    raw = load("remoteok")
    assert "legal" in raw[0], "fixture should retain the notice element"
    assert all(r["title"] for r in rows), "notice element parsed as a job"
    assert len(rows) == len(raw) - 1, "wrong number of jobs — notice not skipped"


@check("himalayas: pages by rows actually returned, not the limit requested")
def _himalayas():
    requested.clear()
    page = load("himalayas")
    n = len(page["jobs"])

    def handler(request):
        requested.append(str(request.url))
        return httpx.Response(200, json=page)

    c = httpx.Client(transport=httpx.MockTransport(handler))
    rows = list(sources.fetch_himalayas(c, limit=n * 2))
    assert_schema(rows, want_department=False)
    # The API caps pages at 20 no matter what ?limit says. Stepping the offset
    # by the *requested* size skipped most of every page.
    offsets = [u.split("offset=")[1].split("&")[0] for u in requested]
    assert offsets[:2] == ["0", str(n)], \
        f"offset must advance by rows returned ({n}), got {offsets[:2]}"


@check("torre: pages by cursor, because offset is accepted and ignored")
def _torre_pagination():
    requested.clear()
    p0, p1 = load("torre_page0"), load("torre_page1")

    def handler(request):
        url = str(request.url)
        requested.append(url)
        if "/suite/opportunities/" in url:
            return httpx.Response(200, json=load("torre_detail"))
        return httpx.Response(200, json=p1 if "after=" in url else p0)

    c = httpx.Client(transport=httpx.MockTransport(handler))
    rows = list(sources.fetch_torre(c, ["solutions engineer"], per_role=6,
                                    descriptions=False))
    assert_schema(rows, want_department=False)
    searches = [u for u in requested if "_search" in u]
    assert len(searches) >= 2, f"never paged: {searches}"
    assert any("after=" in u for u in searches), (
        "second page must be requested with the pagination cursor — Torre "
        "returns page one again for any offset")
    urls = [r["url"] for r in rows]
    assert len(set(urls)) == len(urls), f"duplicate rows across pages: {urls}"


@check("torre: never requests a page larger than the server accepts")
def _torre_page_cap():
    requested.clear()
    p0 = load("torre_page0")

    def handler(request):
        requested.append(str(request.url))
        return httpx.Response(200, json=p0)

    c = httpx.Client(transport=httpx.MockTransport(handler))
    list(sources.fetch_torre(c, ["solutions engineer"], per_role=200,
                             descriptions=False))
    sizes = [int(u.split("size=")[1].split("&")[0]) for u in requested if "size=" in u]
    assert sizes, "no sized request issued"
    assert max(sizes) <= sources.TORRE_MAX_PAGE, (
        f"requested size {max(sizes)} — Torre answers HTTP 400 "
        f'"Request size ... too large" above roughly 36')


@check("torre: sends the server-side role filter, not an unfiltered crawl")
def _torre_role_filter():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content) if request.content else {})
        return httpx.Response(200, json={"results": [], "pagination": {}})

    c = httpx.Client(transport=httpx.MockTransport(handler))
    list(sources.fetch_torre(c, ["solutions engineer"], per_role=3, descriptions=False))
    assert sent, "no request issued"
    blob = json.dumps(sent[0])
    assert "skill/role" in blob and "solutions engineer" in blob, (
        f"role filter missing from body {blob!r} — unfiltered this endpoint "
        "returns ~305k postings")


@check("torre: remote postings keep their country, anywhere-remote stays open")
def _torre_location():
    for job, want in [
        ({"remote": True, "locations": ["United States"],
          "place": {"remote": True, "locationType": "remote_countries"}},
         "Remote - United States"),
        ({"remote": True, "locations": ["Sweden"],
          "place": {"remote": True, "locationType": "remote_countries"}},
         "Remote - Sweden"),
        ({"remote": True, "locations": [],
          "place": {"remote": True, "anywhere": True,
                    "locationType": "remote_anywhere"}}, "Remote - Worldwide"),
        ({"remote": False, "locations": ["Colombia"], "place": {"remote": False}},
         "Colombia"),
    ]:
        got = sources._torre_location(job)
        assert got == want, f"{job['locations']} -> {got!r}, want {want!r}"
    # The country has to survive, or the US gate can't tell these apart.
    assert geo.classify(sources._torre_location(
        {"remote": True, "locations": ["United States"], "place": {}})) == "us"
    assert geo.classify(sources._torre_location(
        {"remote": True, "locations": ["Sweden"], "place": {}})) == "elsewhere"


@check("torre: only USD annual pay reaches the salary parser")
def _torre_compensation():
    usd = {"compensation": {"data": {"currency": "USD", "periodicity": "yearly",
                                     "minAmount": 180000.0, "maxAmount": 270000.0}}}
    assert sal.parse_salary(sources._torre_pay(usd)) == (180_000, 270_000)
    # A 1.1M SEK salary read as dollars would be a wildly wrong comp signal.
    sek = {"compensation": {"data": {"currency": "SEK", "periodicity": "yearly",
                                     "minAmount": 1119000.0, "maxAmount": 1400000.0}}}
    assert sources._torre_pay(sek) == "", "non-USD currency must be dropped"
    # "to-be-agreed" postings report 0.0 rather than null.
    tba = {"compensation": {"data": {"currency": "USD", "periodicity": "yearly",
                                     "minAmount": 0.0, "maxAmount": 0.0}}}
    assert sources._torre_pay(tba) == "", "zero-amount posting must not yield a salary"
    monthly = {"compensation": {"data": {"currency": "USD", "periodicity": "monthly",
                                         "minAmount": 5000.0, "maxAmount": 7000.0}}}
    assert sources._torre_pay(monthly) == "", "monthly rate is not an annual salary"


@check("rss: splits 'Company: Role' titles when company_from_title is set")
def _rss():
    raw = (FIX / "feed.rss").read_bytes()
    rows = list(sources.fetch_rss(
        client_for({"example.test": raw}), "wwr", "https://example.test/f.rss", True))
    assert_schema(rows, want_department=False)
    assert any(r["company"] for r in rows), "company never extracted from title"
    for r in rows:
        assert not r["title"].startswith(f"{r['company']}:"), \
            f"company left embedded in title: {r['title']!r}"


@check("every adapter agrees on the same record shape")
def _common_schema():
    got = {}
    got["greenhouse"] = list(sources.fetch_greenhouse(
        client_for({"greenhouse": load("greenhouse")}), "x"))
    got["ashby"] = list(sources.fetch_ashby(client_for({"ashby": load("ashby")}), "x"))
    got["recruitee"] = list(sources.fetch_recruitee(
        client_for({"recruitee": load("recruitee")}), "x"))
    got["workable"] = list(sources.fetch_workable(
        client_for({"workable": load("workable")}), "x"))
    got["comeet"] = list(sources.fetch_comeet(
        client_for({"comeet": load("comeet")}), "x", "u", "t"))
    keysets = {name: set(rows[0]) for name, rows in got.items() if rows}
    first = next(iter(keysets.values()))
    for name, ks in keysets.items():
        assert ks == first, f"{name} diverges: {ks ^ first}"



# ---------- fetch_all (the loop every ingest goes through) ----------

@check("fetch_all runs every configured source, survives one failing, honours `only`")
def _fetch_all():
    def board(slug, urls):
        return [{"url": u, "title": f"{slug} role", "company": slug} for u in urls]

    def fake_greenhouse(client, b):
        if b == "dead":
            raise httpx.ConnectError("board gone")
        return board(b, ["https://x.test/gh/1", ""])  # a url-less row is dropped

    fakes = {"fetch_greenhouse": fake_greenhouse,
             "fetch_lever": lambda c, x: board(x, ["https://x.test/lv/1"]),
             "fetch_remoteok": lambda c: board("remoteok", ["https://x.test/ro/1"])}
    real = {name: getattr(sources, name) for name in fakes}
    for name, fn in fakes.items():
        setattr(sources, name, fn)
    try:
        config = {"sources": {"greenhouse": ["dead", "acme"], "lever": ["globex"],
                              "remoteok": True}}
        results = {label: (jobs, err) for label, jobs, err in sources.fetch_all(config)}
        only = [label for label, _, _ in sources.fetch_all(config, only="lever")]
        config["sources"]["off"] = ["greenhouse"]  # switched off in Settings, boards kept
        switched = [label for label, _, _ in sources.fetch_all(config)]
    finally:
        for name, fn in real.items():
            setattr(sources, name, fn)

    assert list(results) == ["greenhouse:dead", "greenhouse:acme", "lever:globex",
                             "remoteok"], list(results)
    jobs, err = results["greenhouse:dead"]
    assert jobs == [] and isinstance(err, httpx.ConnectError), "a dead board must not stop the run"
    assert [j["url"] for j in results["greenhouse:acme"][0]] == ["https://x.test/gh/1"]
    assert results["lever:globex"][1] is None
    assert only == ["lever:globex"], only
    assert switched == ["lever:globex", "remoteok"], switched


@check("workday: Settings lines are searched once per job title, with descriptions only for matches")
def _workday_by_title():
    searched, details = [], []

    def handler(request):
        url = str(request.url)
        if request.method == "POST":
            term = json.loads(request.content)["searchText"]
            searched.append((url, term))
            jobs = {"data analyst": [{"title": "Data Analyst", "externalPath": "/job/Columbus/Data-Analyst_R1"},
                                     {"title": "Payroll Clerk", "externalPath": "/job/Columbus/Clerk_R2"}],
                    "analytics engineer": [{"title": "Data Analyst", "externalPath": "/job/Columbus/Data-Analyst_R1"}]}
            found = jobs.get(term, [])
            return httpx.Response(200, json={"total": len(found), "jobPostings": found})
        details.append(url)
        return httpx.Response(200, json={"jobPostingInfo": {"jobDescription": "<p>SQL and dashboards</p>"}})

    assert sources.workday_board("contoso.wd5/Careers") == {"tenant": "contoso", "wd": 5, "site": "Careers"}
    assert sources.workday_board("not a site") is None
    w = sources.workday_board("contoso.wd5/Careers")
    c = httpx.Client(transport=httpx.MockTransport(handler))
    rows = list(sources.fetch_workday_titles(c, w, ["data analyst", "analytics engineer"],
                                             ["data analyst", "analytics engineer"]))
    assert [u for u, _ in searched] == ["https://contoso.wd5.myworkdayjobs.com/wday/cxs/contoso/Careers/jobs"] * 2
    assert [r["title"] for r in rows] == ["Data Analyst", "Payroll Clerk"], "one row per job, even if two searches find it"
    assert len(details) == 2 and all("Data-Analyst" in u for u in details), details
    assert "SQL" in rows[0]["description"] and "SQL" not in rows[1]["description"]
    busy = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429, headers={"retry-after": "0"})))
    try:
        list(sources.fetch_workday_titles(busy, w, ["data analyst"], []))
        raise AssertionError("a 429 should fail the site")
    except RuntimeError as e:
        assert "limiting requests" in str(e), e
    assert list(sources.fetch_all({"sources": {}})) == [], "no sources configured, nothing runs"


def _icims_card(n, title, place="US-OH-Columbus"):
    return (f'<li class="iCIMS_JobCardItem"><div class="col-xs-12 title">'
            f'<a href="https://careers-contoso.icims.com/jobs/{n}/x/job?in_iframe=1" class="iCIMS_Anchor" '
            f'title="{n} - {title}"><h3>{title}</h3></a></div>'
            f'<div class="col-xs-12 description">Short teaser {n}</div>'
            f'<dl><dt><span class="sr-only field-label">Job Locations</span></dt>'
            f'<dd class="iCIMS_JobHeaderData"><span>{place}</span></dd></dl></li>')


@check("icims: search pages are followed by their next link; descriptions only for matching titles")
def _icims_by_title():
    pages = {"0": '<link rel="next" href="https://careers-contoso.icims.com/jobs/search?pr=1&amp;in_iframe=1">'
                  + _icims_card(11, "Data Analyst") + _icims_card(12, "Payroll Clerk &amp; Admin"),
             "1": _icims_card(13, "Senior Data Analyst", "Remote")}
    asked = []

    def handler(request):
        asked.append(str(request.url))
        if "/jobs/search" in request.url.path:
            return httpx.Response(200, text=pages[request.url.params.get("pr", "0")])
        return httpx.Response(200, text='<div class="iCIMS_JobContent">SQL and dashboards</div><script>x()</script>')

    c = httpx.Client(transport=httpx.MockTransport(handler))
    rows = list(sources.fetch_icims(c, "careers-contoso", ["data analyst"], ["data analyst"]))
    assert [r["title"] for r in rows] == ["Data Analyst", "Payroll Clerk & Admin", "Senior Data Analyst"], rows
    assert rows[0]["url"] == "https://careers-contoso.icims.com/jobs/11/x/job"
    assert rows[0]["company"] == "contoso" and rows[2]["location"] == "Remote"
    assert "SQL" in rows[0]["description"] and "x()" not in rows[0]["description"]
    assert rows[1]["description"] == "Short teaser 12", "non-matching jobs keep the teaser, no extra request"
    assert sum("/jobs/search" not in u for u in asked) == 2, asked

    busy = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    try:
        list(sources.fetch_icims(busy, "careers-contoso", ["data analyst"], []))
        raise AssertionError("a 429 should fail the portal")
    except RuntimeError as e:
        assert "limiting requests" in str(e), e

if __name__ == "__main__":
    main()
