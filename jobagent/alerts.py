"""Turn job-alert emails (LinkedIn, Indeed, Glassdoor, ZipRecruiter) into listings.

job-agent never signs in to these sites. You get the alert emails anyway;
this reads them. Feed it a saved email (.eml), its HTML, or its raw source:

    python -m jobagent import-email alert.eml
    python -m jobagent import-email -          # raw email on stdin

or the dashboard's Import alert email button. The skill in
skills/job-alert-sweep/ does this for every alert in your inbox.

What an alert gives us is a title, company, location and link. There's no
job description, so these listings score on title and location only.

Alert links often carry a sign-in token for your account (ZipRecruiter's
`auth_token`, for one). Links are cut down to the bare job address before
anything is saved, so no token ever lands in the database or an export.
"""

from __future__ import annotations

import email
import email.policy
import html
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

# Link text that's a button, not a job title.
_NOT_TITLES = re.compile(
    r"^(view( job| details| all| more( jobs)?)?|see (all|more)( jobs)?|apply( now)?|1-click apply|"
    r"easy apply|save( job)?|unsubscribe|privacy policy|manage alerts?|job alert settings|"
    r"help|learn more|search (for )?jobs|more jobs|show more|edit alert|download.*|get the app)$",
    re.I)
_TRACKING = re.compile(r"[?#].*$")


def _on(host: str, domain: str) -> bool:
    """host is domain or one of its subdomains (not merely ending in its text)."""
    return host == domain or host.endswith("." + domain)


def canonical_job_url(href: str) -> tuple[str, str] | None:
    """(source, clean URL) for a job link from a known alert sender, else None.
    The clean URL keeps only what identifies the job."""
    href = html.unescape(href or "").strip()
    try:
        parts = urlsplit(href)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    query = parse_qs(parts.query)
    if _on(host, "linkedin.com"):
        m = re.search(r"/jobs/view/(?:[^/]*?-)?(\d{6,})", parts.path)
        return ("linkedin-alert", f"https://www.linkedin.com/jobs/view/{m.group(1)}/") if m else None
    if _on(host, "indeed.com"):
        jk = (query.get("jk") or query.get("vjk") or [None])[0]
        if jk and re.fullmatch(r"[0-9a-f]{8,32}", jk):
            return "indeed-alert", f"https://www.indeed.com/viewjob?jk={jk}"
        return None
    if _on(host, "glassdoor.com"):
        jl = (query.get("jobListingId") or query.get("jl") or [None])[0]
        if jl and jl.isdigit():
            return "glassdoor-alert", f"https://www.glassdoor.com/job-listing/index.htm?jl={jl}"
        if "/job-listing/" in parts.path:
            return "glassdoor-alert", "https://www.glassdoor.com" + parts.path
        return None
    if _on(host, "ziprecruiter.com"):
        # /km/<id> and /k/l/<id> are per-job redirects; /ekm/ is footer links.
        if re.match(r"^/(km|k/l|c/[^/]+/Job)/", parts.path):
            return "ziprecruiter-alert", "https://www.ziprecruiter.com" + parts.path
        return None
    return None


class _Collector(HTMLParser):
    """Flattens an email into an ordered list of ("text", str) and
    ("link", href, text) items, skipping <style>, <script> and <head>."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[tuple] = []
        self._skip = 0
        self._link: list | None = None

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head", "title"):
            self._skip += 1
        elif tag == "a":
            a = dict(attrs)
            self._link = [a.get("href") or "", [], a.get("title") or ""]
        elif tag in ("br", "p", "li", "tr", "td", "div", "h1", "h2", "h3", "table"):
            self.items.append(("break",))

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head", "title") and self._skip:
            self._skip -= 1
        elif tag == "a" and self._link is not None:
            href, parts, title_attr = self._link
            self.items.append(("link", href, _clean(" ".join(parts)) or _clean(title_attr)))
            self._link = None
        elif tag in ("p", "li", "td", "div", "h1", "h2", "h3"):
            self.items.append(("break",))

    def handle_data(self, data):
        if self._skip:
            return
        if self._link is not None:
            self._link[1].append(data)
        elif data.strip():
            self.items.append(("text", data))


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _lines_after(items: list[tuple], start: int, limit: int = 4) -> list[str]:
    """The next few lines of plain text after a link, up to the next job link."""
    lines, buf = [], []
    for item in items[start:]:
        if item[0] == "link":
            if canonical_job_url(item[1]):
                break
            continue
        if item[0] == "break":
            if _clean(" ".join(buf)):
                lines.append(_clean(" ".join(buf)))
            buf = []
            if len(lines) >= limit:
                break
        else:
            buf.append(item[1])
    if _clean(" ".join(buf)) and len(lines) < limit:
        lines.append(_clean(" ".join(buf)))
    return lines


def _company_location(lines: list[str]) -> tuple[str | None, str | None]:
    lines = [l for l in lines if not _NOT_TITLES.match(l) and len(l) <= 120]
    if not lines:
        return None, None
    first = re.split(r" [·•|] ", " ".join(lines[0].split()), maxsplit=1)
    if len(first) == 2:  # "Acme · Chicago, IL" on one line
        return first[0], first[1]
    location = lines[1] if len(lines) > 1 else None
    if location:
        location = re.split(r" [·•] ", " ".join(location.split()))[0]  # "Springfield, IL • In-person"
    return first[0], location


def parse_html(body: str) -> list[dict]:
    collector = _Collector()
    collector.feed(body)
    items = collector.items
    jobs: dict[str, dict] = {}
    for i, item in enumerate(items):
        if item[0] != "link":
            continue
        found = canonical_job_url(item[1])
        title = item[2]
        if not found or not title or _NOT_TITLES.match(title) or not 3 <= len(title) <= 150:
            continue
        source, url = found
        if url in jobs:
            continue
        company, location = _company_location(_lines_after(items, i + 1))
        jobs[url] = {"source": source, "url": url, "title": title, "company": company,
                     "location": location, "description": None, "posted_at": None}
    return list(jobs.values())


def parse_text(body: str) -> list[dict]:
    """Plain-text alerts: a title line, then the job link (bare or in <...>),
    then company and location lines."""
    lines = [l.strip() for l in body.splitlines()]
    jobs: dict[str, dict] = {}
    for i, line in enumerate(lines):
        for href in re.findall(r"https?://[^\s<>\"]+", line):
            found = canonical_job_url(href)
            if not found or found[1] in jobs:
                continue
            before = line[:line.find(href)].rstrip().rstrip("<").rstrip()
            prev = next((l for l in reversed(lines[:i]) if l), "")
            title = before or prev
            if not title or _NOT_TITLES.match(title) or len(title) > 150:
                continue
            after = [re.sub(r"^[*\-•]\s*", "", l) for l in lines[i + 1:i + 6]]
            company, location = _company_location([l for l in after if l and "http" not in l])
            jobs[found[1]] = {"source": found[0], "url": found[1], "title": title,
                              "company": company, "location": location,
                              "description": None, "posted_at": None}
    return list(jobs.values())


def parse_message(raw: str | bytes) -> list[dict]:
    """Listings from a raw email (.eml / "Show original"), an HTML body, or
    plain text. HTML is preferred when both are present."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    head = raw[:4000]
    if re.search(r"^(content-type|mime-version|from|subject):", head, re.I | re.M) and "\n\n" in raw.replace("\r\n", "\n"):
        msg = email.message_from_string(raw, policy=email.policy.default)
        part = msg.get_body(preferencelist=("html", "plain"))
        if part is not None:
            body = part.get_content()
            return parse_html(body) if part.get_content_type() == "text/html" else parse_text(body)
    lowered = raw.lower()
    if re.search(r"<a\s", lowered) and "href" in lowered:
        return parse_html(raw)
    return parse_text(raw)


def add_listings(d, config: dict, jobs: list[dict]) -> dict:
    """Insert and score parsed listings. Returns counts plus the new listings."""
    from . import matcher

    added = []
    for job in jobs:
        job_id = d.jobs.upsert(job)
        if job_id is None:
            continue
        value, reasons = matcher.score(job, config)
        d.jobs.set_score(job_id, value, reasons)
        added.append({"id": job_id, "title": job["title"], "company": job["company"],
                      "score": value})
    d.commit()
    return {"found": len(jobs), "added": len(added), "duplicates": len(jobs) - len(added),
            "listings": added}
