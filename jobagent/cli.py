"""Command line entry point: python -m jobagent <command>"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import textwrap
import webbrowser
from pathlib import Path

from . import matcher, sources
from . import locations as geo
from . import salary as sal
from .db import ROOT, Database, STATUSES

CONFIG_PATH = ROOT / "config.json"


def load_config(path: Path = CONFIG_PATH) -> dict:
    if not path.exists():
        sys.exit(f"missing {path} — copy config.example.json to config.json "
                 "and edit it for your own search")
    return json.loads(path.read_text(encoding="utf-8"))


def _emit(args, result: dict) -> None:
    """With --json, print one JSON object as the last line of output. The
    dashboard reads it and words the result for people; the lines printed
    before it stay as the log."""
    if getattr(args, "json", False):
        print(json.dumps(result))


def _run_ingest(d: Database, config: dict, only: str | None = None):
    """Fetch + score all sources. Returns (new, seen, new_matches, failed),
    where failed lists the labels of sources that couldn't be read."""
    floor = config.get("min_score", 0)
    new = seen = 0
    new_matches: list[dict] = []
    failed: list[str] = []

    for label, jobs, error in sources.fetch_all(config, only=only):
        if error:
            print(f"  ! {label}: {type(error).__name__}: {error}")
            failed.append(label)
            continue
        added = 0
        for job in jobs:
            job_id = d.jobs.upsert(job)
            if job_id is not None:
                value, reasons = matcher.score(job, config)
                d.jobs.set_score(job_id, value, reasons)
                added += 1
                if value >= floor:
                    new_matches.append({**job, "id": job_id, "score": value})
        d.commit()
        new, seen = new + added, seen + len(jobs)
        print(f"  + {label}: {added} new / {len(jobs)} listings")

    new_matches.sort(key=lambda j: -j["score"])
    return new, seen, new_matches, failed


def cmd_ingest(args) -> None:
    config = load_config()
    with Database() as d:
        new, seen, matches, failed = _run_ingest(d, config, only=args.source)
        print(f"\n{new} new listings ({seen} seen). Status: {d.jobs.counts()}")
    _emit(args, {"new": new, "seen": seen, "matches": len(matches), "failed": failed})


def cmd_digest(args) -> None:
    """Scheduled-run entry point: ingest, then report new matches to a file."""
    from datetime import date

    from . import autotailor
    from .db import ROOT

    config = load_config()
    with Database() as d:
        new, seen, matches, failed = _run_ingest(d, config)

    # Job-alert emails, if a mailbox is connected in Settings.
    from . import mailbox
    mail_note, mail = "", None
    if mailbox.SETTINGS_PATH.exists():
        try:
            with Database() as d:
                r = mailbox.check(d, config)
            mail = {k: r[k] for k in ("emails", "imported", "added", "duplicates", "trashed")}
            mail["unrecognised"] = len(r["unrecognised"])
            mail_note = (f"{r['added']} new listing(s) from {r['imported']} job-alert email(s)"
                         + (f"; {len(r['unrecognised'])} email(s) left in the inbox" if r["unrecognised"] else ""))
        except mailbox.MailError as exc:
            mail = {"error": mailbox.message(exc.code)}
            mail_note = f"job-alert emails not checked: {mail['error']}"
        print(mail_note)

    # Auto-tailor a resume for each new match, and enforce 30-day retention.
    for j in matches:
        try:
            autotailor.generate(j["id"])
        except SystemExit as exc:
            print(f"  ! tailor [{j['id']}]: {exc}")
    purged = autotailor.purge_old()
    if purged:
        print(f"purged {purged} tailored resume(s) past {autotailor.RETENTION_DAYS} days")

    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    out = reports / f"digest-{date.today().isoformat()}.md"

    lines = [
        f"# job-agent digest — {date.today().isoformat()}",
        "",
        f"{new} new listings ingested ({seen} seen). "
        f"**{len(matches)} new match(es)** at score >= {config.get('min_score', 0)}.",
        "",
    ]
    if mail_note:
        lines += [mail_note[0].upper() + mail_note[1:] + ".", ""]
    # Things waiting on you: replies that suggest a status move, and
    # applications that have gone quiet.
    days = config.get("follow_up_days", 14)
    with Database() as d:
        updates = d.jobs.pending_suggestions()
        quiet = d.jobs.follow_ups(days if type(days) is int else 14)
    if updates:
        lines += ["## Replies from employers", ""]
        lines += [f"- {u['company']}, {u['title']}: looks like **{u['status']}** "
                  f"(\"{u['evidence']}\"). Confirm on the dashboard." for u in updates]
        lines.append("")
    if quiet:
        lines += ["## Time to follow up", ""]
        lines += [f"- {q['company']}, {q['title']}: no news for {q['days_quiet']} days ({q['status']})" for q in quiet]
        lines.append("")
    for j in matches:
        lines += [
            f"## [{j['id']}] {j['title']} — {j['company'] or j['source']}  (score {j['score']})",
            f"- {j['location'] or 'location n/a'}",
            f"- {j['url']}",
            f"- apply: `python -m jobagent.greenhouse apply {j['id']}`"
            if j["source"].startswith("greenhouse:") else "",
            "",
        ]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{len(matches)} new matches -> {out}")
    _emit(args, {"new": new, "seen": seen, "matches": len(matches), "failed": failed,
                 "mail": mail, "report": out.name, "updates": len(updates), "follow_ups": len(quiet)})


def cmd_import_email(args) -> int:
    """Listings from job-alert emails. Exit code 2 means no listings were found
    in at least one email (an unknown layout), so a sweep shouldn't delete it."""
    from . import alerts

    config = load_config()
    results, missed = [], 0
    with Database() as d:
        for path in args.files:
            raw = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
            result = {"file": path, **alerts.add_listings(d, config, alerts.parse_message(raw))}
            missed += result["found"] == 0
            results.append(result)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            print(f"{r['file']}: {r['found']} found, {r['added']} new, {r['duplicates']} already had"
                  + ("  (no listings recognised in this email)" if r["found"] == 0 else ""))
            for job in r["listings"]:
                print(f"  + [{job['id']}] {job['title']} @ {job['company'] or '?'}  (score {job['score']})")
    return 2 if missed else 0


def cmd_rescore(args) -> None:
    with Database() as d:
        n = matcher.rescore_all(d.jobs, load_config())
        d.commit()
    print(f"rescored {n} listings")
    _emit(args, {"rescored": n})


def cmd_list(args) -> None:
    config = load_config()
    floor = args.min_score if args.min_score is not None else config.get("min_score", 0)
    with Database() as d:
        rows = d.jobs.query(min_score=floor, status=args.status, limit=args.limit)

    if not rows:
        print("nothing matched — try a lower --min-score, or run ingest first")
        return

    for row in rows:
        company = row["company"] or row["source"]
        pct = matcher.to_percent(row["score"])
        where = (", ".join(p for p in (row["city"], row["state"]) if p)
                 or geo.remote_label(row["city"], row["state"], row["country"])
                 or row["location"] or "location n/a")
        pay = sal.format_salary(row["salary_min"], row["salary_max"])
        print(f"[{row['id']:>4}] match {pct:>3}/100  {row['title']}  —  {company}")
        print(f"        {where}  |  {row['status']}"
              + (f"  |  {pay}" if pay else "")
              + (f"  |  HM: {row['hiring_manager']}" if row["hiring_manager"] else ""))
        risk = geo.onsite_risk(row["description"])
        if risk:
            print(f"        !! may require office presence: {', '.join(risk)}")
        print(f"        {row['url']}")
        print(f"        why: {row['reasons']}\n")
    print(f"{len(rows)} shown (match >= {matcher.to_percent(floor)}/100)")


def cmd_show(args) -> None:
    with Database() as d:
        row = d.jobs.get(args.id)
    if not row:
        sys.exit(f"no listing with id {args.id}")
    print(f"{'title':>14}: {row['title']}")
    print(f"{'company':>14}: {row['company']}")
    print(f"{'department':>14}: {row['department'] or '—'}")
    print(f"{'location':>14}: {row['location'] or '—'}")
    print(f"{'city':>14}: {row['city'] or '—'}")
    print(f"{'state':>14}: {row['state'] or '—'}")
    print(f"{'country':>14}: {row['country'] or '—'}")
    print(f"{'salary':>14}: {sal.format_salary(row['salary_min'], row['salary_max']) or '—'}")
    risk = geo.onsite_risk(row["description"])
    if risk:
        print(f"{'location risk':>14}: {', '.join(risk)}  (JD body, not the location field)")
    for field in ("source", "reasons", "status", "hiring_manager", "posted_at", "url"):
        value = row[field]
        print(f"{field:>14}: {value if value is not None else '—'}")
    pct = matcher.to_percent(row["score"])
    print(f"{'match':>14}: {pct}/100 (raw {row['score']})")
    print("\n" + textwrap.fill(row["description"] or "", 88))


def cmd_set_hm(args) -> None:
    with Database() as d:
        if not d.jobs.get(args.id):
            sys.exit(f"no listing with id {args.id}")
        name = args.name or None
        d.jobs.set_hiring_manager(args.id, name)
        d.commit()
    print(f"{args.id} -> hiring_manager: {name or '(cleared)'}")


def cmd_mark(args) -> None:
    with Database() as d:
        d.jobs.set_status(args.id, args.status)
        d.commit()
    print(f"{args.id} -> {args.status}")


def cmd_delete(args) -> None:
    with Database() as d:
        row = d.jobs.get(args.id)
        if not row:
            sys.exit(f"no listing with id {args.id}")
        if not args.yes:
            confirm = input(f"Delete [{args.id}] {row['title']} @ {row['company']}? [y/N] ")
            if confirm.strip().lower() != "y":
                print("cancelled")
                return
        d.jobs.delete(args.id)
        d.commit()
    print(f"{args.id} deleted")


def cmd_open(args) -> None:
    with Database() as d:
        row = d.jobs.get(args.id)
    if not row:
        sys.exit(f"no listing with id {args.id}")
    webbrowser.open(row["url"])


ADAPTER_BY_SOURCE = {"greenhouse": "greenhouse", "ashby": "ashby"}
ADAPTER_BY_DOMAIN = {"greenhouse.io": "greenhouse", "ashbyhq.com": "ashby",
                     "icims.com": "icims", "myworkdayjobs.com": "workday"}


def _adapter_name_for(target: str, jobs) -> str:
    """Which ATS adapter handles this DB id or URL? `jobs` is a JobRepository."""
    if target.isdigit():
        row = jobs.get(int(target))
        if not row:
            sys.exit(f"no listing with id {target}")
        prefix = row["source"].split(":", 1)[0]
        name = ADAPTER_BY_SOURCE.get(prefix)
        if not name:
            sys.exit(f"listing {target} is from {row['source']!r} — no queueable "
                     "adapter (workday/icims need their session-login flow)")
        return name
    for domain, name in ADAPTER_BY_DOMAIN.items():
        if domain in target:
            if name in ("icims", "workday"):
                sys.exit(f"{name} applications need a login session first — use "
                         f"python -m jobagent.{name}")
            return name
    sys.exit(f"can't route {target!r} to an adapter")


def cmd_apply(args) -> None:
    """Route mixed targets to the right adapters, preserving order per ATS."""
    import importlib

    from . import applyflow

    with Database() as d:
        groups: dict[str, list[str]] = {}
        for t in args.targets:
            groups.setdefault(_adapter_name_for(t, d.jobs), []).append(t)

    for name, targets in groups.items():
        if len(groups) > 1:
            print(f"\n##### {name} ({len(targets)} application(s))")
        adapter = importlib.import_module(f".{name}", package=__package__)
        applyflow.run(adapter, targets, args.resume,
                      getattr(args, "headless", False),
                      getattr(args, "screenshot", None))


TASK_NAME = "job-agent daily digest"


def cmd_schedule(args) -> int | None:
    """Switch the daily automation on/off, or check it. Wraps schtasks."""
    import subprocess

    def schtasks(*extra) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["schtasks", *extra, "/tn", TASK_NAME],
            capture_output=True, text=True,
        )

    if args.state == "status":
        from .db import ROOT

        result = schtasks("/query", "/fo", "list", "/v")
        if result.returncode != 0:
            print("scheduled task not found — `schedule on` creates it")
            _emit(args, {"exists": False, "enabled": False})
            return
        wanted = ("Status:", "Next Run Time:", "Last Run Time:", "Last Result:",
                  "Scheduled Task State:")
        info = {}
        for line in result.stdout.splitlines():
            if line.strip().startswith(wanted):
                print(" ", line.strip())
                key, _, value = line.strip().partition(":")
                info.setdefault(key, value.strip())
        never = ("", "N/A", "11/30/1999 12:00:00 AM")  # schtasks' "never run"
        _emit(args, {
            "exists": True,
            "enabled": info.get("Scheduled Task State", "").lower() == "enabled",
            "next_run": None if info.get("Next Run Time", "") in never else info["Next Run Time"],
            "last_run": None if info.get("Last Run Time", "") in never else info["Last Run Time"],
            # 0 = success, 267011 = has not run yet; anything else is a failed run.
            "last_ok": info.get("Last Result", "0") in ("0", "267011"),
        })
        return

    if args.state == "on" and schtasks("/query").returncode != 0:
        # First time: create the task. The installed app runs its own exe;
        # a source checkout runs digest.bat, which also keeps a log.
        from .db import ROOT

        if getattr(sys, "frozen", False):
            command = f'"{sys.executable}" digest'
        else:
            command = f'"{ROOT / "digest.bat"}"'
        result = schtasks("/create", "/f", "/tr", command, "/sc", "daily", "/st", "08:00")
        if result.returncode != 0:
            print(result.stderr.strip() or result.stdout.strip())
            _emit(args, {"ok": False})
            return 1
    flag = "/enable" if args.state == "on" else "/disable"
    result = schtasks("/change", flag)
    if result.returncode == 0:
        print(f"daily digest automation: {args.state.upper()}")
        if args.state == "off":
            print("(nothing runs by itself now — `python -m jobagent digest` "
                  "still works manually)")
        _emit(args, {"ok": True, "enabled": args.state == "on"})
    else:
        print(result.stderr.strip() or result.stdout.strip())
        _emit(args, {"ok": False})
        return 1


def cmd_tailor(args) -> None:
    """Compare your resume against one listing's job description."""
    from . import resume as rz
    from .db import ROOT

    with Database() as d:
        row = d.jobs.get(args.id)
    if not row:
        sys.exit(f"no listing with id {args.id}")

    config = load_config()
    vocab = config.get("resume_analysis", {}).get("vocab")
    vocab = set(vocab) if vocab else None

    profile_path = ROOT / "profile.json"
    if not profile_path.exists():
        sys.exit(f"missing {profile_path} — copy profile.example.json to "
                 "profile.json and fill in your own info")
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    resume_path = args.resume or profile.get("resume_path", "")
    if not resume_path or not Path(resume_path).exists():
        sys.exit(f"resume not found: {resume_path!r} — set resume_path in profile.json")
    resume_text = rz.read_docx(resume_path)

    jd = row["description"] or ""
    if len(jd) < 500 and row["source"].startswith("workday:"):
        # Workday list rows carry no body; pull the posting detail live.
        import httpx

        from . import sources as src

        m = re.match(r"(https://([^.]+)\.wd\d+\.myworkdayjobs\.com)/en-US/([^/]+)(/.*)", row["url"])
        if m:
            base, tenant, site, path = m.groups()
            with httpx.Client() as client:
                jd = src._workday_description(client, base, tenant, site, path) or jd

    if len(jd) < 200:
        sys.exit("no usable job description for this listing")

    result = rz.analyze(resume_text, jd, vocab=vocab)
    print(f"{row['title']}  —  {row['company']}\n{row['url']}\n")
    print(f"JD emphasises {result['jd_terms']} distinct terms; "
          f"your resume already shows {result['coverage']:.0%} of them.\n")

    print("ALREADY ON YOUR RESUME (lead with these):")
    for term, w in result["matched"][:15]:
        print(f"  + {term}")

    print("\nIN THE JD, NOT ON YOUR RESUME:")
    print("  Reword real experience to use these terms where they genuinely apply.")
    print("  Anything you can't honestly claim, leave out — it's interview prep, not padding.\n")
    for term, w in result["missing"][:20]:
        print(f"  - {term}")


def cmd_export(args) -> None:
    config = load_config()
    floor = args.min_score if args.min_score is not None else config.get("min_score", 0)
    with Database() as d:
        rows = d.jobs.query(min_score=floor, status=args.status, limit=10_000)
    out = Path(args.out)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["id", "score", "title", "company", "location", "status", "url"])
        for r in rows:
            writer.writerow([r["id"], r["score"], r["title"], r["company"],
                             r["location"], r["status"], r["url"]])
    print(f"wrote {len(rows)} rows to {out}")


# Packaged default — used whenever config.json has no "role_families" section.
# A broad cross-industry taxonomy, so find-hm gives sensible department keywords
# out of the box; override it in config.json for a finer split of your own field
# (see config.example.json for the schema). Order matters: the first family with
# a matching term wins, so specific families sit above the catch-all Engineering.
DEFAULT_ROLE_FAMILIES = [
    {"name": "IT & Security", "terms": [
        "system administrator", "systems administrator", "sysadmin", "help desk",
        "helpdesk", "it support", "it specialist", "it manager", "network",
        "security", "infrastructure",
    ], "search_keywords": ["Information Technology", "IT", "Security"]},
    {"name": "Customer Success", "terms": [
        "customer success", "account manager", "customer support",
        "technical support", "support specialist", "implementation", "onboarding",
        "client services", "customer experience",
    ], "search_keywords": ["Customer Success", "Customer Support", "Client Services"]},
    {"name": "Sales", "terms": [
        "sales", "account executive", "business development", "presales",
        "pre-sales", "solutions consultant", "solutions engineer", "partnerships",
    ], "search_keywords": ["Sales", "Business Development"]},
    {"name": "Marketing", "terms": [
        "marketing", "content", "brand", "seo", "growth", "communications",
        "social media", "public relations",
    ], "search_keywords": ["Marketing", "Communications"]},
    {"name": "Product & Program", "terms": [
        "product manager", "product owner", "program manager", "project manager",
        "scrum master",
    ], "search_keywords": ["Product Management", "Program Management"]},
    {"name": "Design", "terms": [
        "designer", "ux", "ui", "user experience", "user research", "creative",
    ], "search_keywords": ["Design", "User Experience"]},
    {"name": "Data", "terms": [
        "data scientist", "data analyst", "data engineer", "analytics",
        "machine learning", "business intelligence", "statistician",
    ], "search_keywords": ["Data", "Analytics", "Data Science"]},
    {"name": "Finance", "terms": [
        "accountant", "accounting", "finance", "financial", "controller",
        "bookkeeper", "payroll", "auditor",
    ], "search_keywords": ["Finance", "Accounting"]},
    {"name": "People", "terms": [
        "recruiter", "recruiting", "talent", "human resources", "hr generalist",
        "people operations",
    ], "search_keywords": ["Human Resources", "Talent Acquisition", "People"]},
    {"name": "Operations", "terms": [
        "operations", "supply chain", "logistics", "procurement", "office manager",
    ], "search_keywords": ["Operations"]},
    {"name": "Engineering", "terms": [
        "engineer", "engineering", "developer", "architect", "devops", "sre",
        "programmer", "qa", "tester",
    ], "search_keywords": ["Engineering", "Software Development"]},
]
# Unclassified titles: the talent team is the one department every company has.
DEFAULT_FALLBACK_SEARCH_KEYWORDS = ["Talent Acquisition", "Recruiting", "Human Resources"]

REPORT_LINE_RE = re.compile(
    r"[^.]*\b(?:report(?:s|ing)?\s+to|led\s+by|team\s+led\s+by)\b[^.]*\.?",
    re.IGNORECASE,
)


def _role_family(title: str, config: dict | None = None) -> tuple[str, list[str]]:
    cfg = (config or {}).get("role_families", {})
    families = cfg.get("families", DEFAULT_ROLE_FAMILIES)
    fallback = cfg.get("fallback_search_keywords", DEFAULT_FALLBACK_SEARCH_KEYWORDS)
    low = title.lower()
    for family in families:
        if any(matcher.has(t, low) for t in family["terms"]):
            return family["name"], family["search_keywords"]
    return "Unclassified", fallback


def _build_hm_search(job_id: int, title: str, company: str, description: str,
                     config: dict | None = None) -> dict:
    """Build the hiring-manager search package for one listing.

    x_ray_query is safe to actually execute (a sanctioned search, not a scrape
    of google.com or linkedin.com). linkedin_jobs_query / linkedin_posts_query
    stay query-only, by design — see README.md's "No LinkedIn automation" rule.
    """
    family, dept_keywords = _role_family(title or "", config)
    dept_or = " OR ".join(f'"{d}"' for d in dept_keywords)
    hits = [m.group(0).strip() for m in REPORT_LINE_RE.finditer(description or "")]
    return {
        "id": job_id,
        "title": title,
        "company": company,
        "role_family": family,
        "x_ray_query": f'site:linkedin.com/in "{company}" "Manager" ({dept_or})',
        "x_ray_executable": True,
        "linkedin_jobs_query": f'"{title}" "{company}"',
        "linkedin_jobs_executable": False,
        "linkedin_posts_query": f'"{title}" "{company}"  (search under Posts, not Jobs)',
        "linkedin_posts_executable": False,
        "report_line_hits": hits[:3],
    }


def cmd_findhm(args) -> None:
    with Database() as d:
        row = d.jobs.get(args.id)
    if not row:
        sys.exit(f"no listing with id {args.id}")

    pkg = _build_hm_search(args.id, row["title"], row["company"] or "", row["description"] or "",
                          load_config())

    if args.json:
        print(json.dumps(pkg, indent=2))
        return

    print(f"[{pkg['id']}] {pkg['title']}  @  {pkg['company']}")
    print(f"role family: {pkg['role_family']}\n")

    print("Google X-ray search (executable — ask me to run this and I will):")
    print(f"  {pkg['x_ray_query']}\n")

    print("LinkedIn Jobs search (query only — paste into LinkedIn yourself):")
    print(f"  {pkg['linkedin_jobs_query']}\n")

    print("LinkedIn Posts search (query only — paste into LinkedIn yourself):")
    print(f"  {pkg['linkedin_posts_query']}\n")

    if pkg["report_line_hits"]:
        print("Reporting-line mentions found in the JD:")
        for h in pkg["report_line_hits"]:
            print(f"  - {textwrap.fill(h, 88, subsequent_indent='    ')}")
        print()
    else:
        print("No reporting-line language found in the JD text — check the ATS "
              "posting page itself for a named recruiter (often in page furniture "
              "not captured in the scraped description).\n")

    print("If nothing surfaces in ~10-15 min, apply cold and move on — see "
          "docs/outreach-playbook.md.")
    print(f'\nFound a name? Record it: python -m jobagent set-hm {args.id} "Name Here"')


def cmd_contact_add(args) -> None:
    with Database() as d:
        cid = d.contacts.add(
            company=args.company, name=args.name, title=args.title,
            channel=args.channel, contacted_at=args.date, outcome=args.outcome,
            follow_up=args.follow_up, listing_id=args.listing,
        )
        d.commit()
    print(f"logged contact {cid}: {args.name} @ {args.company}")


def cmd_contact_list(args) -> None:
    with Database() as d:
        rows = d.contacts.list(company=args.company, channel=args.channel)
    if not rows:
        print("no contacts logged yet — see: python -m jobagent contact add --help")
        return
    for r in rows:
        listing = f"  [listing {r['listing_id']}]" if r["listing_id"] else ""
        print(f"[{r['id']}] {r['contacted_at']}  {r['name']} ({r['title'] or 'title unknown'})"
              f"  @  {r['company']}{listing}")
        if r["channel"]:
            print(f"      via {r['channel']}")
        if r["outcome"]:
            print(textwrap.fill(r["outcome"], 88, initial_indent="      outcome: ",
                                subsequent_indent="               "))
        if r["follow_up"]:
            print(textwrap.fill(r["follow_up"], 88, initial_indent="      follow-up: ",
                                subsequent_indent="                 "))
        print()


def cmd_contact_show(args) -> None:
    with Database() as d:
        r = d.contacts.get(args.id)
    if not r:
        sys.exit(f"no contact with id {args.id}")
    for field in ("company", "name", "title", "channel", "contacted_at", "listing_id", "created_at"):
        print(f"{field:>12}: {r[field]}")
    print("\noutcome:")
    print(textwrap.fill(r["outcome"] or "(none logged)", 88))
    print("\nfollow-up:")
    print(textwrap.fill(r["follow_up"] or "(none logged)", 88))


def cmd_contact_update(args) -> None:
    with Database() as d:
        if not d.contacts.get(args.id):
            sys.exit(f"no contact with id {args.id}")
        fields = {k: v for k, v in {
            "outcome": args.outcome, "follow_up": args.follow_up,
            "title": args.title, "channel": args.channel,
        }.items() if v is not None}
        if not fields:
            sys.exit("nothing to update — pass at least one of "
                     "--outcome/--follow-up/--title/--channel")
        d.contacts.update(args.id, **fields)
        d.commit()
    print(f"updated contact {args.id}: {', '.join(fields)}")


def cmd_contact_delete(args) -> None:
    with Database() as d:
        row = d.contacts.get(args.id)
        if not row:
            sys.exit(f"no contact with id {args.id}")
        if not args.yes:
            confirm = input(f"Delete contact [{args.id}] {row['name']} @ {row['company']}? [y/N] ")
            if confirm.strip().lower() != "y":
                print("cancelled")
                return
        d.contacts.delete(args.id)
        d.commit()
    print(f"contact {args.id} deleted")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobagent", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ingest", help="fetch listings from configured sources")
    p.add_argument("--source", help="only sources whose label contains this string")
    p.add_argument("--json", action="store_true", help="also print the result as JSON (for the dashboard)")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("import-email", help="add listings from job-alert emails (.eml/.html/.txt, or - for stdin)")
    p.add_argument("files", nargs="+")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=cmd_import_email)

    p = sub.add_parser("rescore", help="re-apply config.json rules to stored listings")
    p.add_argument("--json", action="store_true", help="also print the result as JSON (for the dashboard)")
    p.set_defaults(func=cmd_rescore)

    p = sub.add_parser("digest", help="ingest + write a new-matches report (for the scheduled task)")
    p.add_argument("--json", action="store_true", help="also print the result as JSON (for the dashboard)")
    p.set_defaults(func=cmd_digest)

    p = sub.add_parser("schedule", help="daily automation switch: on / off / status")
    p.add_argument("state", choices=["on", "off", "status"])
    p.add_argument("--json", action="store_true", help="also print the result as JSON (for the dashboard)")
    p.set_defaults(func=cmd_schedule)

    p = sub.add_parser("mcp", help="run the MCP server (started by Claude Desktop or another MCP app)")
    p.set_defaults(func=cmd_mcp)

    p = sub.add_parser("mcp-setup", help="show how to add job-agent to Claude Desktop, Claude Code or another MCP app")
    p.add_argument("--add-to-claude-desktop", action="store_true",
                   help="add job-agent to Claude Desktop's settings (keeps a .bak copy)")
    p.set_defaults(func=cmd_mcp_setup)

    p = sub.add_parser("directory", help="the list of companies on each job site: status, refresh, or sweep (save the ones hiring for your titles)")
    p.add_argument("directory_command", choices=["status", "refresh", "sweep"], nargs="?", default="status")
    p.add_argument("--crawls", type=int, default=2, help="how many recent Common Crawl crawls to read")
    p.add_argument("--site", action="append", help="refresh only this job site (repeatable)")
    p.add_argument("--out", help="where to write the list (default: your job-agent data folder)")
    p.set_defaults(func=cmd_directory)

    p = sub.add_parser("list", help="show ranked matches")
    p.add_argument("--min-score", type=int)
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--limit", type=int, default=25)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="full detail for one listing")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("set-hm", help="record the hiring manager's name on a listing")
    p.add_argument("id", type=int)
    p.add_argument("name", help="hiring manager name, or \"\" to clear")
    p.set_defaults(func=cmd_set_hm)

    p = sub.add_parser("mark", help="set status on a listing")
    p.add_argument("id", type=int)
    p.add_argument("status", choices=STATUSES)
    p.set_defaults(func=cmd_mark)

    p = sub.add_parser("delete", help="permanently delete a listing")
    p.add_argument("id", type=int)
    p.add_argument("-y", "--yes", action="store_true", help="skip confirmation")
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("open", help="open a listing in your browser")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_open)

    p = sub.add_parser("apply", help="apply to one listing (auto-routes to the right ATS)")
    p.add_argument("targets", nargs=1, help="DB listing id or job URL")
    p.add_argument("--resume")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--screenshot")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("queue", help="chain applications; mixed ATSes group automatically")
    p.add_argument("targets", nargs="+", help="DB listing ids or job URLs")
    p.add_argument("--resume")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("tailor", help="gap-report your resume against one listing")
    p.add_argument("id", type=int)
    p.add_argument("--resume", help="path to .docx (default: profile.json resume_path)")
    p.set_defaults(func=cmd_tailor)

    p = sub.add_parser("find-hm", help="build hiring-manager search templates for one listing")
    p.add_argument("id", type=int)
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=cmd_findhm)

    p = sub.add_parser("contact", help="track networking contacts (warm intros, HM conversations)")
    contact_sub = p.add_subparsers(dest="contact_command", required=True)

    ca = contact_sub.add_parser("add", help="log a new contact")
    ca.add_argument("--company", required=True)
    ca.add_argument("--name", required=True)
    ca.add_argument("--title", help="their role/title, if known")
    ca.add_argument("--channel", help="e.g. LinkedIn, Slack, email, referral")
    ca.add_argument("--date", help="YYYY-MM-DD, defaults to today")
    ca.add_argument("--outcome", help="what happened / what they said")
    ca.add_argument("--follow-up", help="what to watch for / when to check back")
    ca.add_argument("--listing", type=int, help="linked jobs.db listing id, if any")
    ca.set_defaults(func=cmd_contact_add)

    cl = contact_sub.add_parser("list", help="show all logged contacts")
    cl.add_argument("--company", help="filter by company (substring match)")
    cl.add_argument("--channel", help="filter by channel (exact match)")
    cl.set_defaults(func=cmd_contact_list)

    cs = contact_sub.add_parser("show", help="full detail for one contact")
    cs.add_argument("id", type=int)
    cs.set_defaults(func=cmd_contact_show)

    cu = contact_sub.add_parser("update", help="update outcome/follow-up on a contact")
    cu.add_argument("id", type=int)
    cu.add_argument("--outcome")
    cu.add_argument("--follow-up")
    cu.add_argument("--title")
    cu.add_argument("--channel")
    cu.set_defaults(func=cmd_contact_update)

    cd = contact_sub.add_parser("delete", help="permanently delete a contact")
    cd.add_argument("id", type=int)
    cd.add_argument("-y", "--yes", action="store_true", help="skip confirmation")
    cd.set_defaults(func=cmd_contact_delete)

    p = sub.add_parser("export", help="dump matches to CSV")
    p.add_argument("--out", default="jobs.csv")
    p.add_argument("--min-score", type=int)
    p.add_argument("--status", choices=STATUSES)
    p.set_defaults(func=cmd_export)

    return parser


def cmd_directory(args) -> int:
    from . import directory
    if args.directory_command == "sweep":
        print("Checking every company on the list for jobs matching your titles. This takes a while.")
        try:
            result = directory.sweep()
        except (ValueError, OSError) as exc:
            print(exc)
            return 1
        added = sum(map(len, result["added"].values()))
        print(f"Checked {result['checked']:,} companies; saved {added:,} hiring for your titles.")
        for ats, slugs in result["added"].items():
            print(f"  {ats}: {', '.join(slugs)}")
        return 0
    if args.directory_command == "refresh":
        print("Reading Common Crawl's index for company job boards. This takes a while.")
        try:
            data = directory.refresh(Path(args.out) if args.out else None, crawls=args.crawls, sites=args.site)
        except RuntimeError as exc:
            print(exc)
            return 1
        boards = data["boards"]
    else:
        data = directory.load()
        boards = data["boards"]
        print(f"Company list: {data['source'] or 'none'}, built {data['built'] or 'never'}")
        last = directory.last_sweep()
        print(f"Last search of all companies: {last['date'] if last else 'never'}")
    for ats, slugs in boards.items():
        print(f"  {ats:<16}{len(slugs):>8,}")
    print(f"  {'total':<16}{sum(map(len, boards.values())):>8,}")
    return 0


def cmd_mcp(args) -> None:
    from . import mcp_server
    mcp_server.main()


def cmd_mcp_setup(args) -> int:
    import json

    from . import mcp_setup
    if args.add_to_claude_desktop:
        try:
            path = mcp_setup.add_to_desktop()
        except mcp_setup.SetupError as exc:
            print(exc)
            return 1
        print(f"Added job-agent to Claude Desktop ({path}). Quit Claude Desktop fully and open it again.")
        return 0
    print("Claude Desktop: run this command again with --add-to-claude-desktop, or add this to")
    print(f"{mcp_setup.desktop_status()['path'] or 'your MCP app settings'}:\n")
    print(json.dumps(mcp_setup.snippet(), indent=2))
    print("\nClaude Code:\n")
    print("  " + mcp_setup.claude_code_command())
    return 0


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    code = args.func(args)
    if code:
        sys.exit(code)
