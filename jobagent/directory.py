"""The company directory: company boards on the supported job sites, as
{ats: [slug, ...]}, so people don't have to add companies one by one.

No job site publishes a list of the companies using it, so `refresh()`
reads Common Crawl's public URL index for each job site's host and keeps
the board name from each URL. A ready-made list ships with job-agent
(jobagent/data/company_directory.json); a refresh writes a newer one to the
user's data folder, which then wins.

Refreshing is slow on purpose: one request at a time with retries, because
the index server is shared and often answers 504.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

from .db import BUNDLE, ROOT

INDEX = "https://index.commoncrawl.org"
BUNDLED = BUNDLE / "jobagent" / "data" / "company_directory.json"
USER_FILE = ROOT / "company_directory.json"
SLUG = re.compile(r"[A-Za-z0-9-]{1,80}")
SKIP = {"embed", "v1", "api", "j", "jobs", "careers", "search", "static", "assets",
        "www", "app", "blog", "support", "help", "status"}


def _first_path(url: str) -> str:
    return urlsplit(url).path.strip("/").split("/")[0]


def _greenhouse(url: str) -> str:
    parts = urlsplit(url)
    if parts.path.startswith("/embed/"):  # boards.greenhouse.io/embed/job_board?for=acme
        return (parse_qs(parts.query).get("for") or [""])[0]
    return _first_path(url)


def _subdomain(url: str) -> str:
    return (urlsplit(url).hostname or "").split(".")[0]


# job site -> (Common Crawl URL queries, how to read the board name off a URL)
SITES = {
    "greenhouse": (["boards.greenhouse.io/*", "job-boards.greenhouse.io/*"], _greenhouse),
    "lever": (["jobs.lever.co/*"], _first_path),
    "ashby": (["jobs.ashbyhq.com/*"], _first_path),
    "smartrecruiters": (["jobs.smartrecruiters.com/*"], _first_path),
    "workable": (["apply.workable.com/*"], _first_path),
    "recruitee": (["*.recruitee.com"], _subdomain),
}


def board_from_url(ats: str, url: str) -> str | None:
    slug = SITES[ats][1](url)
    if not SLUG.fullmatch(slug or "") or slug.lower() in SKIP:
        return None
    return slug


def load() -> dict:
    """The newest directory: the user's refreshed one, else the shipped one.
    {"built": "YYYY-MM-DD", "source": "refreshed"|"shipped", "boards": {ats: [slug]}}"""
    for path, source in ((USER_FILE, "refreshed"), (BUNDLED, "shipped")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        return {"built": data.get("built"), "source": source,
                "boards": {ats: data.get("boards", {}).get(ats, []) for ats in SITES}}
    return {"built": None, "source": None, "boards": {ats: [] for ats in SITES}}


def _get(client: httpx.Client, url: str, params: dict, tries: int = 4) -> httpx.Response | None:
    for attempt in range(tries):
        try:
            r = client.get(url, params=params, timeout=60)
            if r.status_code == 200:
                return r
            if r.status_code == 404:  # nothing captured for this query
                return None
        except httpx.HTTPError:
            pass
        time.sleep(5 * 2 ** attempt)
    return None


def _pages(client: httpx.Client, crawl: str, query: str) -> int | None:
    """How many index pages a query has in a crawl; None if the index didn't answer."""
    r = _get(client, f"{INDEX}/{crawl}-index", {"url": query, "output": "json", "showNumPages": "true"})
    try:
        return json.loads(r.text).get("pages", 0) if r else None
    except ValueError:
        return None


def _urls(client: httpx.Client, crawl: str, query: str, on_page=lambda page, pages: None):
    endpoint = f"{INDEX}/{crawl}-index"
    pages = _pages(client, crawl, query) or 0
    for page in range(pages):
        on_page(page + 1, pages)
        r = _get(client, endpoint, {"url": query, "output": "json", "fl": "url", "page": page})
        for line in (r.text.splitlines() if r else []):
            try:
                yield json.loads(line)["url"]
            except (ValueError, KeyError):
                continue
        time.sleep(1)


def refresh(out: Path | None = None, crawls: int = 2, progress=print) -> dict:
    """Rebuild the directory from the newest `crawls` Common Crawl crawls and
    write it to `out` (default: the user's data folder). Keeps what the
    previous list had, so a crawl that times out never shrinks it."""
    out = out or USER_FILE
    found = {ats: {s.lower(): s for s in slugs} for ats, slugs in load()["boards"].items()}
    with httpx.Client(headers={"User-Agent": "job-agent company directory"}) as client:
        r = _get(client, f"{INDEX}/collinfo.json", {})
        if not r:
            raise RuntimeError("Common Crawl's index didn't answer. Try again later.")
        # The newest crawls whose index answers; a busy one is skipped, not waited on.
        ids = []
        for crawl in [c["id"] for c in r.json()[:crawls + 3]]:
            if len(ids) < crawls and _pages(client, crawl, "jobs.lever.co/*") is not None:
                ids.append(crawl)
        if not ids:
            raise RuntimeError("Common Crawl's index didn't answer. Try again later.")
        for n, crawl in enumerate(ids, 1):
            for ats, (queries, _) in SITES.items():
                for query in queries:
                    def on_page(page, pages, ats=ats):
                        progress(f"crawl {n} of {len(ids)}, {ats}: page {page} of {pages}, "
                                 f"{len(found[ats]):,} companies so far")
                    for url in _urls(client, crawl, query, on_page):
                        slug = board_from_url(ats, url)
                        if slug:
                            found[ats].setdefault(slug.lower(), slug)
                progress(f"{ats}: {len(found[ats]):,} companies")
    data = {"built": date.today().isoformat(), "crawls": ids,
            "boards": {ats: sorted(s.values(), key=str.lower) for ats, s in found.items()}}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(out)
    return data
