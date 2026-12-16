"""Local read/track UI for job-agent. Run: python -m jobagent.webapp

Serves a single-page dashboard over jobs.db: browse/filter/search matches,
change status inline, view full listing detail, browse/log contacts, and run
every CLI action (ingest/rescore/digest/schedule/tailor/find-hm/apply) from
the UI. Pipeline actions shell out to the real CLI via subprocess so there's
one code path for both interfaces.
"""

from __future__ import annotations

import csv
import io
import json
import re
import os
import subprocess
import sys
import threading
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from flask import Flask, Response, jsonify, request

from . import cli, directory, facts, matcher, sources
from . import locations as geo
from . import salary as sal
from .db import BUNDLE, ENGAGED, ROOT, STATUSES, Database

STALE_DAYS = 30
# An application with no movement after this long is worth a nudge; config.json
# "follow_up_days" overrides it, and 0 turns the reminders off.
FOLLOW_UP_DAYS = 14
PIPELINE_COLUMNS = (*ENGAGED, "rejected")


def _posted_days_ago(posted_at: str | None) -> int | None:
    """Best-effort age in days for a posted_at string. Formats vary wildly
    across sources (ISO, RFC822 RSS dates, date-only Workable strings) —
    returns None when it can't be parsed rather than guessing, so an
    unparseable date is never mislabeled stale."""
    if not posted_at:
        return None
    for parser in (lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")),
                   parsedate_to_datetime):
        try:
            dt = parser(posted_at)
        except (ValueError, TypeError):
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).days
    return None


def is_stale(posted_at: str | None) -> bool:
    days = _posted_days_ago(posted_at)
    return days is not None and days > STALE_DAYS

app = Flask(__name__, static_folder="static", template_folder="templates")

PY = sys.executable
# How to run a job-agent command in a child process: the installed app's own
# exe takes the command directly; from source it's `python -m jobagent`.
JOBAGENT = [PY] if getattr(sys, "frozen", False) else [PY, "-m", "jobagent"]

# JOB_AGENT_PORT moves the dashboard off 5151 if something else uses it.
PORT = int(os.environ.get("JOB_AGENT_PORT") or 5151)
_ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}


@app.before_request
def _block_cross_origin_writes():
    """CSRF guard: reject state-changing requests whose Origin isn't this
    dashboard. This server binds to 127.0.0.1 only, but that doesn't stop a
    page open in another tab from firing a cross-origin POST/DELETE at it —
    some of these endpoints are consequential (delete, launching a real
    browser with real profile data for Apply), so it's worth the check even
    though GET requests (read-only) are left unrestricted."""
    if request.method in ("POST", "PATCH", "DELETE", "PUT"):
        origin = request.headers.get("Origin")
        if origin is not None and origin not in _ALLOWED_ORIGINS:
            return jsonify({"error": "cross-origin request blocked"}), 403


def _safe_load_config() -> tuple[dict | None, tuple | None]:
    """cli.load_config() calls sys.exit() when config.json is missing — fine
    for a CLI, but SystemExit inside a Flask request thread just kills that
    request silently instead of returning a real error. Convert it here.
    Returns (config, None) on success or (None, (json_response, status)) to
    return directly from the caller."""
    try:
        return cli.load_config(), None
    except SystemExit:
        # Deliberately not str(e): load_config()'s message embeds the absolute
        # path of config.json, and there's no reason to hand a filesystem
        # layout to an HTTP response. The full message still reaches the CLI,
        # which is where it's actually useful.
        return None, (jsonify({
            "error": "Finish setting up first: open Settings, fill in what "
                     "you're looking for, and click Save.",
        }), 400)


# ---------- settings (setup screen + settings tab) ----------
#
# The form edits only the fields listed here; everything else in config.json /
# profile.json (workday/comeet/rss source objects, role_families, _notes, ...)
# is read, left alone, and written back untouched. Paths are dotted keys into
# the JSON. The same spec drives validation here and form rendering in app.js.

PROFILE_PATH = ROOT / "profile.json"
_YES_NO = ["Yes", "No"]

SETTINGS_FIELDS = [
    # (file, path, type, label, help, section)
    ("config", "titles.include", "list", "Target job titles",
     "One per line. A listing must contain one of these in its title.", "Search"),
    ("config", "titles.exclude", "list", "Never show titles containing",
     "One per line, e.g. intern.", "Search"),
    ("config", "keywords.boost", "weights", "Keyword weights",
     "One per line as keyword: weight. Positive ranks higher, negative ranks lower.", "Search"),
    ("config", "keywords.block", "list", "Reject listings mentioning",
     "One per line, e.g. commission only.", "Search"),
    ("config", "companies.exclude", "list", "Companies to hide", "One per line.", "Search"),
    ("config", "min_score", "int", "Minimum match score",
     "Listings below this are hidden by default.", "Search"),
    ("config", "locations.united_states_only", "bool", "US listings only", "", "Location"),
    ("config", "locations.unknown_ok", "bool", "Keep listings with no location", "", "Location"),
    ("config", "locations.local_cities", "list", "Local cities",
     "One per line. If set, only remote jobs or jobs in these cities are kept.", "Location"),
    ("config", "locations.home_state", [""] + geo.US_STATES, "Your state",
     "Remote jobs open only in certain states are kept when yours is one of them.", "Location"),
    ("config", "sources.greenhouse", "list", "Greenhouse boards",
     "Company slug from job-boards.greenhouse.io/<slug>", "Sources"),
    ("config", "sources.lever", "list", "Lever boards", "Slug from jobs.lever.co/<slug>", "Sources"),
    ("config", "sources.ashby", "list", "Ashby boards", "Slug from jobs.ashbyhq.com/<slug>", "Sources"),
    ("config", "sources.smartrecruiters", "list", "SmartRecruiters boards",
     "Case-sensitive slug from jobs.smartrecruiters.com/<slug>", "Sources"),
    ("config", "sources.recruitee", "list", "Recruitee boards",
     "Subdomain from <slug>.recruitee.com", "Sources"),
    ("config", "sources.workable", "list", "Workable boards",
     "Slug from apply.workable.com/<slug>", "Sources"),
    ("config", "sources.icims", "list", "iCIMS boards",
     "Subdomain from <slug>.icims.com, e.g. careers-acme", "Sources"),
    ("config", "sources.workday", "list", "Workday sites",
     "From the careers page address: <company>.wd5.myworkdayjobs.com/<site> is written company.wd5/site",
     "Sources"),
    ("config", "sources.off", "list", "Job sites turned off", "", "Sources"),
    ("config", "sources.remoteok", "bool", "Include RemoteOK feed",
     "Broad feed: more listings, more noise.", "Sources"),
    ("profile", "name.first", "text", "First name", "", "Profile"),
    ("profile", "name.last", "text", "Last name", "", "Profile"),
    ("profile", "email", "text", "Email", "", "Profile"),
    ("profile", "phone.number", "text", "Phone", "", "Profile"),
    ("profile", "address.city", "text", "City", "", "Profile"),
    ("profile", "address.state", "text", "State", "", "Profile"),
    ("profile", "linkedin", "text", "LinkedIn URL", "", "Profile"),
    ("profile", "resume_path", "text", "Resume file (.docx)",
     "Upload your resume, or type the full path to a .docx on this computer.", "Profile"),
    ("profile", "questions.work_authorization_us", _YES_NO, "Authorized to work in the US?", "",
     "Application answers"),
    ("profile", "questions.require_sponsorship", _YES_NO, "Need visa sponsorship?", "",
     "Application answers"),
    ("profile", "questions.willing_to_relocate", _YES_NO, "Willing to relocate?", "",
     "Application answers"),
    ("profile", "questions.remote_ok", "bool", "Open to remote work", "", "Application answers"),
    ("config", "follow_up_days", "int", "Follow-up reminder (days)",
     "Remind me when an application has had no news for this many days. 0 turns reminders off.", "Reminders"),
]
_FIELD_TYPES = {(f, p): t for f, p, t, *_ in SETTINGS_FIELDS}
# Identity fields in profile.example.json hold placeholders ("Your", "you@example.com");
# a fresh profile starts with them blank rather than pre-filled with fake data.
_PROFILE_PLACEHOLDERS = ("name.first", "name.last", "email", "phone.number",
                         "linkedin", "resume_path")


def _settings_paths() -> dict:
    return {"config": cli.CONFIG_PATH, "profile": PROFILE_PATH}


def _get_path(d: dict, path: str):
    for key in path.split("."):
        if not isinstance(d, dict) or key not in d:
            return None
        d = d[key]
    return d


def _set_path(d: dict, path: str, value) -> None:
    *parents, last = path.split(".")
    for key in parents:
        if not isinstance(d.get(key), dict):
            d[key] = {}
        d = d[key]
    d[last] = value


def _strip_examples(obj):
    """Drop the example.json placeholders ("example-company-board-slug", ...)
    so a first-run form starts empty instead of pre-filled with fake values."""
    if isinstance(obj, dict):
        return {k: _strip_examples(v) for k, v in obj.items() if "example" not in k}
    if isinstance(obj, list):
        return [_strip_examples(v) for v in obj if "example" not in json.dumps(v)]
    return obj


def _load_settings_file(which: str) -> tuple[dict, bool]:
    """(data, exists). Falls back to the .example.json template, placeholders
    stripped, when the real file hasn't been created yet."""
    path = _settings_paths()[which]
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8")), True
    example = BUNDLE / (path.stem + ".example.json")
    data = _strip_examples(json.loads(example.read_text(encoding="utf-8")))
    if which == "profile":
        for p in _PROFILE_PLACEHOLDERS:
            _set_path(data, p, "")
    return data, False


def _validate_field(kind, value):
    """Return the cleaned value or raise ValueError."""
    if kind == "list":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError("Enter one item per line.")
        return [v.strip() for v in value if v.strip()]
    if kind == "weights":
        if not isinstance(value, dict) or not all(
                isinstance(k, str) and type(v) is int for k, v in value.items()):
            raise ValueError("Write each line as keyword: number, for example python: 10.")
        return {k.strip(): v for k, v in value.items() if k.strip()}
    if kind == "int":
        if type(value) is not int or not 0 <= value <= 10000:
            raise ValueError("Enter a whole number, for example 40.")
        return value
    if kind == "bool":
        if not isinstance(value, bool):
            raise ValueError("Tick or untick the box.")
        return value
    if kind == "text":
        if not isinstance(value, str):
            raise ValueError("Enter text here.")
        return value.strip()
    if isinstance(kind, list):  # fixed choices
        if value not in kind:
            raise ValueError("Pick one of the options in the list.")
        return value
    raise ValueError("unknown field type")


def _write_json_atomic(path: Path, data: dict) -> None:
    # Write-then-rename so a crash mid-write can't leave a half-written config.
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _shown(path: str, value):
    """Workday sites can be config objects; Settings shows each as one line."""
    if path == "sources.workday" and isinstance(value, list):
        return [v if isinstance(v, str) else sources.workday_line(v)
                for v in value if sources.workday_board(v)]
    return value


def _keep_workday_objects(old, lines: list[str]) -> list:
    """Saving Settings writes lines; keep a config object (with its own search
    or page limit) for any line that still names it."""
    objects = {sources.workday_line(v).lower(): v for v in old or []
               if isinstance(v, dict) and sources.workday_board(v)}
    return [objects.get(line.lower(), line) for line in lines]


@app.get("/api/settings")
def api_settings_get():
    files = {w: _load_settings_file(w) for w in ("config", "profile")}
    return jsonify({
        "configured": all(exists for _, exists in files.values()),
        "fields": [{"file": f, "path": p, "type": t, "label": label, "help": help_,
                    "section": section, "value": _shown(p, _get_path(files[f][0], p))}
                   for f, p, t, label, help_, section in SETTINGS_FIELDS],
    })


@app.put("/api/settings")
def api_settings_put():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "expected a JSON object"}), 400
    errors, updates = {}, {"config": {}, "profile": {}}
    for which in ("config", "profile"):
        values = body.get(which) or {}
        if not isinstance(values, dict):
            return jsonify({"error": f"{which} must be an object"}), 400
        for path, value in values.items():
            kind = _FIELD_TYPES.get((which, path))
            if kind is None:
                errors[f"{which}.{path}"] = "not an editable setting"
                continue
            try:
                updates[which][path] = _validate_field(kind, value)
            except ValueError as e:
                errors[f"{which}.{path}"] = str(e)
    if errors:
        return jsonify({"error": "some settings are invalid", "fields": errors}), 400

    for which, values in updates.items():
        if not values:
            continue
        data, _ = _load_settings_file(which)
        for path, value in values.items():
            if which == "config" and path == "sources.workday":
                value = _keep_workday_objects(_get_path(data, path), value)
            _set_path(data, path, value)
        _write_json_atomic(_settings_paths()[which], data)

    warnings = []
    resume = updates["profile"].get("resume_path")
    if resume and not Path(resume).is_file():
        warnings.append("Resume file not found at that path; Tailor and Apply need it.")
    if updates["config"]:
        warnings.append("Search settings changed: click Re-rank jobs to score the jobs you already have again.")
    return jsonify({"ok": True, "warnings": warnings})


RESUME_UPLOAD = ROOT / "resume" / "resume.docx"  # resume/ is git-ignored
MAX_RESUME_BYTES = 5_000_000


@app.post("/api/resume")
def api_resume_upload():
    """Save an uploaded .docx as the resume Tailor, Apply and AI match work from."""
    from . import resume as rz

    f = request.files.get("file")
    if not f or not f.filename.lower().endswith(".docx"):
        return jsonify({"error": "Choose a Word resume (.docx)."}), 400
    data = f.read(MAX_RESUME_BYTES + 1)
    if len(data) > MAX_RESUME_BYTES:
        return jsonify({"error": "That file is over 5 MB."}), 400
    RESUME_UPLOAD.parent.mkdir(parents=True, exist_ok=True)
    tmp = RESUME_UPLOAD.with_suffix(".upload")
    tmp.write_bytes(data)
    try:
        text = rz.read_docx(tmp)
    except Exception:  # noqa: BLE001 - any parse failure means "not a usable .docx"
        tmp.unlink(missing_ok=True)
        return jsonify({"error": "That file couldn't be read as a Word document."}), 400
    if not text.strip():
        tmp.unlink(missing_ok=True)
        return jsonify({"error": "That document has no text in it."}), 400
    tmp.replace(RESUME_UPLOAD)
    profile, _ = _load_settings_file("profile")
    profile["resume_path"] = str(RESUME_UPLOAD)
    _write_json_atomic(PROFILE_PATH, profile)
    return jsonify({"resume_path": str(RESUME_UPLOAD), "filename": f.filename,
                    "words": len(text.split()), "preview": text[:300]})


def _search_config(body: dict):
    """Saved settings, with the search the user is editing laid over them
    (the setup wizard hasn't saved anything yet). Returns (config, error)."""
    config, err = _safe_load_config()
    config = dict(config or {})
    s = body.get("search") if isinstance(body.get("search"), dict) else {}

    def strings(v, n=50):
        return [x.strip()[:100] for x in v if isinstance(x, str) and x.strip()][:n] if isinstance(v, list) else None
    if strings(s.get("titles")) is not None:
        config["titles"] = {**config.get("titles", {}), "include": strings(s["titles"])}
    if strings(s.get("avoid"), 500) is not None:
        config["companies"] = {**config.get("companies", {}), "exclude": strings(s["avoid"], 500)}
    if strings(s.get("cities")) is not None or isinstance(s.get("us_only"), bool):
        loc = dict(config.get("locations", {}))
        if strings(s.get("cities")) is not None:
            loc["local_cities"] = strings(s["cities"])
        if isinstance(s.get("us_only"), bool):
            loc["united_states_only"] = s["us_only"]
        config["locations"] = loc
    if not [t for t in config.get("titles", {}).get("include", []) if t.strip()]:
        return None, (jsonify({"error": "Add the job titles you want first."}), 400)
    return config, None


@app.post("/api/companies/suggest")
def api_companies_suggest():
    """A wide list of companies hiring for the saved job titles, from the AI,
    each checked for a job board with open jobs. Not saved: the user picks."""
    from . import companies, llm
    settings = llm.load_settings()
    if not settings:
        return jsonify({"error": "No API key set up.", "needs_key": True}), 400
    config, err = _search_config(request.get_json(silent=True) or {})
    if err:
        return err
    try:
        return jsonify(companies.suggest(config, settings))
    except llm.LLMError as e:
        return jsonify({"error": llm.message(e.code, settings["provider"])}), 502


@app.post("/api/companies/check")
def api_companies_check():
    """Check a pasted list of company names (one per line) for job boards."""
    from . import companies
    body = request.get_json(silent=True) or {}
    names = companies.clean_names(body.get("names"))
    if not names:
        return jsonify({"error": "Paste one company name per line."}), 400
    config, err = _search_config(body)
    if err:
        return err
    return jsonify(companies.check(names, config))


@app.post("/api/companies/prompt")
def api_companies_prompt():
    """The no-key path: a prompt to paste into claude.ai or chatgpt.com."""
    from . import companies
    config, err = _search_config(request.get_json(silent=True) or {})
    if err:
        return err
    return jsonify({"prompt": companies.build_prompt(config, for_chat=True)})


@app.get("/api/boards/find")
def api_boards_find():
    from . import sources

    company = (request.args.get("company") or "").strip()
    if not company or len(company) > 100:
        return jsonify({"error": "enter a company name (up to 100 characters)"}), 400
    return jsonify({"company": company, "boards": sources.find_boards(company)})


@app.get("/api/settings/suggestions")
def api_settings_suggestions():
    config, _ = _load_settings_file("config")
    statuses = (*matcher.KEPT, *matcher.DISMISSED)
    with Database() as d:
        rows = [(r["status"], r["title"]) for r in d.jobs.by_statuses(statuses)]
    boost = config.get("keywords", {}).get("boost", {})
    return jsonify({"suggestions": matcher.suggest_weights(rows, boost),
                    "triaged": len(rows)})


def _run_cli(*args: str, timeout: int = 120) -> dict:
    """Run `python -m jobagent <args>` and capture the result. Blocking —
    only for commands that finish in seconds (ingest/rescore/digest/schedule).
    Never raises; failures come back as ok=False with returncode/stderr."""
    try:
        # cwd is the data folder, which isn't the code folder when
        # JOB_AGENT_HOME is set, so tell `python -m jobagent` where the code is.
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(
            filter(None, [str(BUNDLE), os.environ.get("PYTHONPATH")]))}
        proc = subprocess.run(
            [*JOBAGENT, *args],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=timeout,
        )
        out = {"ok": proc.returncode == 0, "returncode": proc.returncode,
               "stdout": proc.stdout, "stderr": proc.stderr}
    except subprocess.TimeoutExpired as e:
        out = {"ok": False, "returncode": None, "error": "timeout",
               "stdout": e.stdout or "", "stderr": f"timed out after {timeout}s"}
    # Commands run with --json end with one JSON line: the result the
    # dashboard words for people. stdout/stderr stay for the log.
    last = (out["stdout"] or "").strip().rsplit("\n", 1)[-1]
    if last.startswith("{"):
        try:
            out["result"] = json.loads(last)
        except ValueError:
            pass
    if not out["ok"] and "error" not in out:
        out["error"] = "failed"
        app.logger.warning("jobagent %s failed: %s", " ".join(args), (out["stderr"] or "").strip()[-2000:])
    return out


def _run_pipeline(*args: str, timeout: int) -> dict:
    """Ingest/rescore/digest need settings; say so instead of running."""
    if not cli.CONFIG_PATH.exists():
        return {"ok": False, "error": "not_configured"}
    return _run_cli(*args, "--json", timeout=timeout)


def row_to_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


def job_to_dict(row) -> dict:
    d = row_to_dict(row)
    d["score_pct"] = matcher.to_percent(row["score"])
    d["remote_label"] = geo.remote_label(row["city"], row["state"], row["country"])
    d["salary_label"] = sal.format_salary(row["salary_min"], row["salary_max"])
    d["stale"] = is_stale(row["posted_at"])
    # Office requirements stated only in the JD body, where the structured
    # location still claims remote. Advisory: right about 1 time in 3.
    d["onsite_risk"] = geo.onsite_risk(row["description"])
    return d


@app.get("/")
def index():
    return app.send_static_file("index.html")


# The company list refresh and the all-companies search each take minutes, so
# they run on a thread and the page polls GET /api/directory for progress.
_jobs = {name: {"running": False, "progress": "", "error": None, "result": None}
         for name in ("refresh", "sweep")}
_jobs_lock = threading.Lock()


def _start(name: str, fn):
    job = _jobs[name]
    with _jobs_lock:
        if job["running"]:
            return jsonify({"ok": True, "already_running": True})
        job.update(running=True, progress="Starting…", error=None, result=None)

    def work():
        try:
            job["result"] = fn(lambda msg: job.update(progress=msg))
        except Exception as exc:  # shown in Settings; nothing is lost
            job["error"] = str(exc) or exc.__class__.__name__
        finally:
            job.update(running=False, progress="")

    threading.Thread(target=work, daemon=True).start()
    return jsonify({"ok": True}), 202


@app.get("/api/directory")
def api_directory():
    d = directory.load()
    sweep_job = dict(_jobs["sweep"])
    if sweep_job["result"]:
        sweep_job["result"] = {"checked": sweep_job["result"]["checked"],
                               "added": sum(map(len, sweep_job["result"]["added"].values()))}
    return jsonify({"built": d["built"], "source": d["source"],
                    "counts": {ats: len(slugs) for ats, slugs in d["boards"].items()},
                    **{k: v for k, v in _jobs["refresh"].items() if k != "result"},
                    "sweep": {**sweep_job, "last": directory.last_sweep()}})


@app.post("/api/directory/refresh")
def api_directory_refresh():
    return _start("refresh", lambda progress: directory.refresh(progress=progress))


@app.post("/api/directory/sweep")
def api_directory_sweep():
    if not cli.CONFIG_PATH.exists():
        return jsonify({"ok": False, "error": "not_configured"}), 400
    return _start("sweep", lambda progress: directory.sweep(progress=progress))


@app.get("/api/mcp")
def api_mcp():
    """How to use job-agent from Claude Desktop, Claude Code or another MCP app."""
    from . import mcp_setup
    try:
        import mcp  # noqa: F401
        available = True
    except ImportError:
        available = False
    return jsonify({"available": available, "snippet": mcp_setup.snippet(),
                    "claude_code": mcp_setup.claude_code_command(), "desktop": mcp_setup.desktop_status()})


@app.post("/api/mcp/claude-desktop")
def api_mcp_add_to_desktop():
    """Add job-agent to Claude Desktop's settings, keeping a .bak copy."""
    from . import mcp_setup
    try:
        path = mcp_setup.add_to_desktop()
    except mcp_setup.SetupError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"path": str(path), "desktop": mcp_setup.desktop_status()})


@app.get("/api/help")
def api_help():
    """The Help tab's questions and answers, from docs/FAQ.md."""
    from . import help as faq
    return jsonify(faq.load())


@app.get("/api/status")
def api_status():
    with Database() as d:
        counts = d.jobs.counts()
        n_contacts = d.conn.execute("SELECT COUNT(*) c FROM contacts").fetchone()["c"]
    config, err = _safe_load_config()
    return jsonify({
        "counts": {s: counts.get(s, 0) for s in STATUSES},
        "total": sum(counts.values()),
        "contacts": n_contacts,
        "statuses": list(STATUSES),
        # Lets the dashboard default its score filter to the same bar the
        # matcher actually applies, so listings the matcher already rejected
        # (score < min_score, or -1 for a hard exclude) aren't the first
        # thing shown — the raw ingest keeps everything for auditing, but
        # that's not what you want staring at you by default.
        "min_score": None if err else config.get("min_score", 0),
        "configured": not err and PROFILE_PATH.exists(),
    })


@app.get("/api/jobs")
def api_jobs_list():
    has_hm = request.args.get("has_hiring_manager")
    with Database() as d:
        rows = d.jobs.query(
            min_score=request.args.get("min_score", type=int),
            status=request.args.get("status") or None,
            q=request.args.get("q") or None,
            company=request.args.get("company") or None,
            state=request.args.get("state") or None,
            source=request.args.get("source") or None,
            has_hiring_manager={"true": True, "false": False}.get(has_hm),
            limit=request.args.get("limit", default=300, type=int),
        )
    return jsonify([job_to_dict(r) for r in rows])


def _follow_up_days() -> int:
    config, _ = _safe_load_config()
    days = (config or {}).get("follow_up_days", FOLLOW_UP_DAYS)
    return days if type(days) is int and days >= 0 else FOLLOW_UP_DAYS


@app.get("/api/reminders")
def api_reminders():
    """What needs the user's attention: status moves suggested by employer
    replies, and applications that have gone quiet."""
    days = _follow_up_days()
    with Database() as d:
        updates = [{k: r[k] for k in ("id", "job_id", "status", "evidence", "subject", "sender",
                                      "title", "company", "current_status")}
                   for r in d.jobs.pending_suggestions()]
        follow_ups = d.jobs.follow_ups(days)
    return jsonify({"updates": updates, "follow_ups": follow_ups, "follow_up_days": days})


@app.post("/api/suggestions/<int:suggestion_id>")
def api_resolve_suggestion(suggestion_id: int):
    """{"accept": true} moves the job to the suggested status; false dismisses it."""
    accept = (request.get_json(silent=True) or {}).get("accept")
    if not isinstance(accept, bool):
        return jsonify({"error": "send accept: true or false"}), 400
    with Database() as d:
        row = d.jobs.resolve_suggestion(suggestion_id, accept)
        d.commit()
    if not row:
        return jsonify({"error": "That update was already handled."}), 404
    return jsonify({"job_id": row["job_id"], "status": row["status"] if accept else None})


@app.get("/api/pipeline")
def api_pipeline():
    """Everything you've engaged with, for the kanban board. `follow_up` flags
    applied or interviewing jobs with no activity for the follow-up period."""
    days = _follow_up_days()
    with Database() as d:
        rows = d.jobs.by_statuses(PIPELINE_COLUMNS)
        quiet = {j["id"] for j in d.jobs.follow_ups(days)}
    jobs = []
    for r in rows:
        j = job_to_dict(r)
        j.pop("description", None)  # the board never shows it; keep the payload small
        days = _posted_days_ago(r["applied_at"])
        j["days_since_applied"] = days
        j["follow_up"] = r["id"] in quiet
        j["next_step_due"] = _next_step_due(r["next_step_at"])
        jobs.append(j)
    return jsonify({"columns": list(PIPELINE_COLUMNS), "follow_up_days": _follow_up_days(),
                    "jobs": jobs})


# Score bands for the funnel, by match percentage.
SCORE_BANDS = ((70, "70%+ match"), (40, "40–69% match"), (0, "under 40% match"))


@app.get("/api/pipeline/funnel")
def api_pipeline_funnel():
    """How far your applications got, by source and by match score: tells you
    which sources and searches are worth your time."""
    with Database() as d:
        rows = d.jobs.funnel_rows()

    def band(score):
        pct = matcher.to_percent(score)
        return next(label for floor, label in SCORE_BANDS if pct >= floor)

    def tally(key):
        groups: dict[str, dict] = {}
        for r in rows:
            g = groups.setdefault(key(r), {"applied": 0, "interviewed": 0, "offers": 0})
            g["applied"] += 1
            g["interviewed"] += bool(r["had_interview"] or r["status"] in ("interviewing", "offer"))
            g["offers"] += bool(r["had_offer"] or r["status"] == "offer")
        return [{"name": k, **v} for k, v in sorted(groups.items(), key=lambda kv: -kv[1]["applied"])]

    order = [label for _, label in SCORE_BANDS]
    return jsonify({"total": tally(lambda r: "All applications"),
                    "by_source": tally(lambda r: r["source"]),
                    "by_score": sorted(tally(lambda r: band(r["score"])), key=lambda g: order.index(g["name"]))})


@app.get("/api/jobs/filter-options")
def api_jobs_filter_options():
    with Database() as d:
        opts = d.jobs.filter_options()
    return jsonify(opts)


@app.post("/api/jobs")
def api_job_add():
    body = request.get_json(silent=True) or {}
    for required in ("title", "url"):
        if not body.get(required):
            return jsonify({"error": f"{required} is required"}), 400
    job = {
        "source": "manual",
        "company": body.get("company") or None,
        "title": body["title"],
        "location": body.get("location") or None,
        "url": body["url"],
        "description": body.get("description") or None,
        "posted_at": None,
    }
    config, err = _safe_load_config()
    if err:
        return err
    with Database() as d:
        job_id = d.jobs.upsert(job)
        if job_id is None:
            return jsonify({"error": "a listing with this URL already exists"}), 409
        value, reasons = matcher.score(job, config)
        d.jobs.set_score(job_id, value, reasons)
        d.commit()
        row = d.jobs.get(job_id)
    return jsonify(job_to_dict(row)), 201


MAX_EMAIL_BYTES = 5_000_000


@app.post("/api/import-email")
def api_import_email():
    """Listings from job-alert emails: {"emails": ["<raw .eml, HTML or text>", ...]}."""
    from . import alerts

    emails = (request.get_json(silent=True) or {}).get("emails")
    if not isinstance(emails, list) or not emails or not all(isinstance(e, str) for e in emails):
        return jsonify({"error": "send one or more emails"}), 400
    if any(len(e) > MAX_EMAIL_BYTES for e in emails):
        return jsonify({"error": "an email is too large (5 MB max)"}), 400
    config, err = _safe_load_config()
    if err:
        return err
    from . import llm
    ai = llm.load_settings()
    ai = ai if ai and ai["read_emails"] else None
    results = []
    with Database() as d:
        for e in emails:
            try:
                jobs, by_ai = alerts.read_email(e, ai)
                ai_error = None
            except llm.LLMError as exc:
                jobs, by_ai, ai_error = [], False, llm.message(exc.code, ai["provider"])
            results.append({**alerts.add_listings(d, config, jobs), "read_by_ai": by_ai,
                            "ai_error": ai_error})
    return jsonify(results)


@app.get("/api/jobs/<int:job_id>")
def api_job_detail(job_id: int):
    with Database() as d:
        row = d.jobs.get(job_id)
    if not row:
        return jsonify({"error": f"no listing with id {job_id}"}), 404
    return jsonify({**job_to_dict(row), "facts": facts.extract(row["description"])})


@app.delete("/api/jobs/<int:job_id>")
def api_job_delete(job_id: int):
    with Database() as d:
        ok = d.jobs.delete(job_id)
        d.commit()
    if not ok:
        return jsonify({"error": f"no listing with id {job_id}"}), 404
    return jsonify({"id": job_id, "deleted": True})


@app.patch("/api/jobs/<int:job_id>")
def api_job_update(job_id: int):
    body = request.get_json(silent=True) or {}
    with Database() as d:
        row = d.jobs.get(job_id)
        if not row:
            return jsonify({"error": f"no listing with id {job_id}"}), 404
        if "next_step" in body or "next_step_at" in body:
            text = (body.get("next_step") or "").strip()
            when = body.get("next_step_at") or ""
            if len(text) > 200:
                return jsonify({"error": "next step must be 200 characters or fewer"}), 400
            if when and not _valid_date(when):
                return jsonify({"error": "next step date must be a date like 2026-12-31"}), 400
            d.jobs.set_next_step(job_id, text or None, when or None)
        if "hiring_manager" in body:
            d.jobs.set_hiring_manager(job_id, body["hiring_manager"] or None)
        d.commit()
        row = d.jobs.get(job_id)
    return jsonify(job_to_dict(row))


def _valid_date(s) -> bool:
    try:
        return isinstance(s, str) and date.fromisoformat(s).isoformat() == s
    except ValueError:
        return False


def _next_step_due(next_step_at: str | None, today: date | None = None) -> str | None:
    """'overdue', 'today', 'soon' (within 2 days) or None, for the board's flags."""
    if not next_step_at:
        return None
    days = (date.fromisoformat(next_step_at) - (today or date.today())).days
    return "overdue" if days < 0 else "today" if days == 0 else "soon" if days <= 2 else None


@app.get("/api/jobs/<int:job_id>/timeline")
def api_job_timeline(job_id: int):
    with Database() as d:
        if not d.jobs.get(job_id):
            return jsonify({"error": f"no listing with id {job_id}"}), 404
        events = [row_to_dict(r) for r in d.jobs.timeline(job_id)]
    return jsonify(events)


@app.post("/api/jobs/<int:job_id>/notes")
def api_job_add_note(job_id: int):
    text = ((request.get_json(silent=True) or {}).get("text") or "").strip()
    if not text or len(text) > 2000:
        return jsonify({"error": "write a note of up to 2000 characters"}), 400
    with Database() as d:
        if not d.jobs.get(job_id):
            return jsonify({"error": f"no listing with id {job_id}"}), 404
        note_id = d.jobs.add_note(job_id, text)
        d.commit()
    return jsonify({"id": note_id}), 201


@app.delete("/api/jobs/<int:job_id>/notes/<int:note_id>")
def api_job_delete_note(job_id: int, note_id: int):
    with Database() as d:
        if not d.jobs.delete_note(job_id, note_id):
            return jsonify({"error": "no such note"}), 404
        d.commit()
    return jsonify({"deleted": note_id})


@app.get("/api/jobs/<int:job_id>/find-hm")
def api_job_findhm(job_id: int):
    with Database() as d:
        row = d.jobs.get(job_id)
    if not row:
        return jsonify({"error": f"no listing with id {job_id}"}), 404
    config, err = _safe_load_config()
    if err:
        return err
    pkg = cli._build_hm_search(job_id, row["title"], row["company"] or "",
                               row["description"] or "", config)
    return jsonify(pkg)


@app.post("/api/jobs/<int:job_id>/tailor")
def api_job_tailor(job_id: int):
    from . import resume as rz

    with Database() as d:
        row = d.jobs.get(job_id)
    if not row:
        return jsonify({"error": f"no listing with id {job_id}"}), 404

    resume_text, err = _resume_text()
    if err:
        return jsonify({"error": err}), 400

    jd = row["description"] or ""
    if len(jd) < 200:
        return jsonify({"error": "no usable job description for this listing"}), 400

    config, err = _safe_load_config()
    if err:
        return err
    vocab = config.get("resume_analysis", {}).get("vocab")
    result = rz.analyze(resume_text, jd, vocab=set(vocab) if vocab else None)
    return jsonify({"id": job_id, "title": row["title"], "company": row["company"],
                    **result})


def _resume_text() -> tuple[str | None, str | None]:
    """(text, None) from the resume named in profile.json, or (None, error).
    Errors name the setting to fix, not a filesystem path."""
    from . import resume as rz

    if not PROFILE_PATH.exists():
        return None, "Set up your profile in Settings first."
    resume_path = json.loads(PROFILE_PATH.read_text(encoding="utf-8")).get("resume_path", "")
    if not resume_path or not Path(resume_path).is_file():
        return None, "Resume file not found. Set the resume path in Settings."
    return rz.read_docx(resume_path), None


# ---------- AI summary and resume match (bring your own key) ----------

@app.get("/api/llm")
def api_llm_get():
    from . import llm
    return jsonify(llm.public_settings())


@app.put("/api/llm")
def api_llm_put():
    from . import llm
    try:
        settings = llm.validate_settings(request.get_json(silent=True) or {})
        llm.save_settings(settings, _write_json_atomic)
    except llm.LLMError as e:
        return jsonify({"error": llm.message(e.code)}), 400
    return jsonify(llm.public_settings())


@app.delete("/api/llm")
def api_llm_delete():
    from . import llm
    llm.forget_settings()
    return jsonify(llm.public_settings())


@app.put("/api/llm/read-emails")
def api_llm_read_emails():
    """Opt in or out of AI reading alert emails the built-in reader can't."""
    from . import llm
    on = (request.get_json(silent=True) or {}).get("on")
    if not isinstance(on, bool):
        return jsonify({"error": "on must be true or false"}), 400
    try:
        llm.set_read_emails(on, _write_json_atomic)
    except llm.LLMError as e:
        return jsonify({"error": llm.message(e.code)}), 400
    return jsonify(llm.public_settings())


@app.post("/api/ai/title-suggestions")
def api_ai_title_suggestions():
    """Job titles that fit the saved resume, each with the resume line it's
    based on. Not saved: the user picks which to add."""
    from . import llm
    settings = llm.load_settings()
    if not settings:
        return jsonify({"error": "No API key set up.", "needs_key": True}), 400
    resume_text, err_msg = _resume_text()
    if err_msg:
        return jsonify({"error": "Upload your resume first.", "needs_resume": True}), 400
    try:
        return jsonify(llm.suggest_titles(resume_text, settings))
    except llm.LLMError as e:
        return jsonify({"error": llm.message(e.code, settings["provider"])}), 502


@app.get("/api/ai/title-prompt")
def api_ai_title_prompt():
    """The no-key path: a prompt with the resume to paste into a chat."""
    from . import llm
    resume_text, _ = _resume_text()
    return jsonify({"prompt": llm.build_titles_prompt(resume_text, for_chat=True),
                    "includes_resume": resume_text is not None})


@app.post("/api/ai/search-suggestions")
def api_ai_search_suggestions():
    """Search settings suggested from a sentence. Not saved: the user reviews them."""
    from . import llm
    description = (request.get_json(silent=True) or {}).get("description")
    if not isinstance(description, str) or len(description.strip()) < 10:
        return jsonify({"error": "Describe the job you want in a sentence or two."}), 400
    settings = llm.load_settings()
    try:
        return jsonify(llm.suggest_search(description, settings))
    except llm.LLMError as e:
        return jsonify({"error": llm.message(e.code, settings and settings["provider"])}), 400


# ---------- job-alert emails from the user's mailbox ----------

@app.get("/api/mail")
def api_mail_get():
    from . import mailbox
    return jsonify(mailbox.public())


@app.put("/api/mail")
def api_mail_put():
    """Connect a mailbox: signs in once to check the details, then saves them."""
    from . import mailbox
    try:
        settings = mailbox.validate(request.get_json(silent=True) or {})
        mailbox.test(settings)
        mailbox.save(settings, _write_json_atomic)
    except mailbox.MailError as e:
        return jsonify({"error": mailbox.message(e.code), "code": e.code}), 400
    return jsonify(mailbox.public())


@app.delete("/api/mail")
def api_mail_delete():
    from . import mailbox
    mailbox.forget()
    return jsonify(mailbox.public())


@app.put("/api/mail/replies")
def api_mail_replies():
    """Turn on or off looking for replies from employers you applied to."""
    from . import mailbox
    on = (request.get_json(silent=True) or {}).get("on")
    if not isinstance(on, bool):
        return jsonify({"error": "send on: true or false"}), 400
    try:
        mailbox.set_replies(on, _write_json_atomic)
    except mailbox.MailError as e:
        return jsonify({"error": mailbox.message(e.code), "code": e.code}), 400
    return jsonify(mailbox.public())


@app.get("/api/mail/provider")
def api_mail_provider():
    """IMAP server and app-password page for an address, so the form can help."""
    from . import mailbox
    address = (request.args.get("address") or "")[:254]
    server, help_url = mailbox.provider(address)
    microsoft = address.rsplit("@", 1)[-1].lower() in mailbox.MICROSOFT
    return jsonify({"server": server, "help_url": help_url, "microsoft": microsoft})


@app.post("/api/mail/check")
def api_mail_check():
    from . import mailbox
    config, err = _safe_load_config()
    if err:
        return err
    try:
        with Database() as d:
            result = mailbox.check(d, config)
    except mailbox.MailError as e:
        return jsonify({"error": mailbox.message(e.code), "code": e.code}), 400
    return jsonify(result)


def _job_for_ai(job_id: int):
    with Database() as d:
        row = d.jobs.get(job_id)
    if not row:
        return None, (jsonify({"error": f"no listing with id {job_id}"}), 404)
    if len(row["description"] or "") < 200:
        return None, (jsonify({"error": "This listing has no usable job description."}), 400)
    return row, None


@app.get("/api/jobs/<int:job_id>/ai-prompt")
def api_job_ai_prompt(job_id: int):
    """The no-key path: a prompt to paste into your own Claude or ChatGPT chat.
    Includes your resume when one is set up; otherwise leaves a placeholder."""
    from . import llm
    row, err = _job_for_ai(job_id)
    if err:
        return err
    resume_text, _ = _resume_text()
    return jsonify({"prompt": llm.build_prompt(row["title"], row["company"] or "",
                                               row["description"], resume_text, for_chat=True),
                    "includes_resume": resume_text is not None})


@app.post("/api/jobs/<int:job_id>/ai-match")
def api_job_ai_match(job_id: int):
    from . import llm
    row, err = _job_for_ai(job_id)
    if err:
        return err
    settings = llm.load_settings()
    if not settings:
        return jsonify({"error": "No API key set up.", "needs_key": True}), 400
    resume_text, err_msg = _resume_text()
    if err_msg:
        return jsonify({"error": err_msg}), 400
    try:
        result = llm.match(row["title"], row["company"] or "", row["description"],
                           resume_text, settings)
    except llm.LLMError as e:
        app.logger.warning("AI match failed for job %s: %s", job_id, e.code)
        return jsonify({"error": llm.message(e.code, settings["provider"])}), 502
    return jsonify({"id": job_id, **result})


@app.get("/api/jobs/<int:job_id>/reread")
def api_job_reread(job_id: int):
    """The posting to reread before applying, plus similar postings already
    applied to (or at the same company) and the lines only this one has."""
    from . import reread
    with Database() as d:
        row = d.jobs.get(job_id)
        if not row:
            return jsonify({"error": f"no listing with id {job_id}"}), 404
        previous = d.conn.execute(
            "SELECT id, title, company, status, applied_at, description FROM jobs "
            "WHERE id != ? AND description IS NOT NULL AND description != '' "
            "AND (applied_at IS NOT NULL OR status IN ('applied', 'interviewing', 'offer') "
            "OR lower(trim(company)) = lower(trim(?)))",
            (job_id, row["company"] or "")).fetchall()
    job = row_to_dict(row)
    return jsonify({"id": job_id, "title": job["title"], "company": job["company"],
                    "description": job["description"] or "",
                    "similar": reread.compare(job, [row_to_dict(r) for r in previous])
                    if job["description"] else []})


@app.post("/api/jobs/<int:job_id>/tailored-resume")
def api_job_tailored_resume_save(job_id: int):
    """Save a copy of your resume with the rewrites you approved for this
    listing. Apply attaches it. {"changes": [{"original", "replacement"}]}"""
    from . import autotailor
    from . import resume as rz

    changes = (request.get_json(silent=True) or {}).get("changes")
    if not isinstance(changes, list) or not changes or len(changes) > 30 \
            or not all(isinstance(c, dict) for c in changes):
        return jsonify({"error": "Tick at least one suggested change to use."}), 400
    if not PROFILE_PATH.exists():
        return jsonify({"error": "Upload your resume in Settings first."}), 400
    base = json.loads(PROFILE_PATH.read_text(encoding="utf-8")).get("resume_path", "")
    if not base or not Path(base).is_file():
        return jsonify({"error": "Upload your resume in Settings first."}), 400
    with Database() as d:
        row = d.jobs.get(job_id)
        if not row:
            return jsonify({"error": f"no listing with id {job_id}"}), 404
        company = re.sub(r"[^\w-]+", "_", (row["company"] or "unknown")).strip("_")[:60]
        autotailor.TAILORED_DIR.mkdir(parents=True, exist_ok=True)
        out = autotailor.TAILORED_DIR / f"{job_id}_{company}.docx"
        tmp = out.with_suffix(".tmp.docx")
        try:
            n = rz.apply_rewrites(base, tmp, changes)
        except rz.RewriteError as e:
            tmp.unlink(missing_ok=True)
            return jsonify({"error": str(e)}), 400
        tmp.replace(out)
        d.jobs.set_resume_path(job_id, str(out))
        d.jobs.add_note(job_id, f"Saved a tailored resume with {n} approved change(s).")
        d.commit()
    return jsonify({"changes": n, "filename": out.name,
                    "download": f"/api/jobs/{job_id}/tailored-resume"})


@app.get("/api/jobs/<int:job_id>/tailored-resume")
def api_job_tailored_resume_get(job_id: int):
    """Download the tailored resume saved for this listing."""
    from flask import send_file

    from . import autotailor
    with Database() as d:
        row = d.jobs.get(job_id)
    path = Path(row["resume_path"]) if row and row["resume_path"] else None
    # Only files job-agent wrote into its own tailored folder are served.
    if not path or not path.is_file() or path.parent.resolve() != autotailor.TAILORED_DIR.resolve():
        return jsonify({"error": "No tailored resume saved for this listing."}), 404
    return send_file(path, as_attachment=True, download_name=path.name)


@app.post("/api/jobs/<int:job_id>/apply")
def api_job_apply(job_id: int):
    with Database() as d:
        row = d.jobs.get(job_id)
        if not row:
            return jsonify({"error": f"no listing with id {job_id}"}), 404
        # Every application starts with a reread of the posting (the dashboard's
        # reread step sends this once the user has gone through it).
        if (request.get_json(silent=True) or {}).get("reread") is not True:
            return jsonify({"error": "Reread the job description first.", "needs_reread": True}), 400
        d.jobs.add_note(job_id, "Reread the job description before applying.")
        d.commit()
    # Fire-and-forget: opens its own browser window for the human to review
    # and submit. Never blocks the web request — this can run for minutes.
    subprocess.Popen([*JOBAGENT, "apply", str(job_id)], cwd=str(ROOT))
    return jsonify({"id": job_id, "launched": True,
                    "message": "Pre-fill launched in a separate browser window — "
                               "review and submit there."})


@app.post("/api/jobs/<int:job_id>/status")
def api_job_set_status(job_id: int):
    body = request.get_json(silent=True) or {}
    status = body.get("status")
    if status not in STATUSES:
        return jsonify({"error": f"status must be one of {STATUSES}"}), 400
    with Database() as d:
        if not d.jobs.get(job_id):
            return jsonify({"error": f"no listing with id {job_id}"}), 404
        d.jobs.set_status(job_id, status)
        d.commit()
    return jsonify({"id": job_id, "status": status})


@app.get("/api/contacts")
def api_contacts_list():
    with Database() as d:
        rows = d.contacts.list(
            company=request.args.get("company") or None,
            channel=request.args.get("channel") or None,
        )
    return jsonify([row_to_dict(r) for r in rows])


@app.get("/api/contacts/filter-options")
def api_contacts_filter_options():
    with Database() as d:
        channels = d.contacts.channel_options()
    return jsonify({"channel": channels})


@app.delete("/api/contacts/<int:contact_id>")
def api_contact_delete(contact_id: int):
    with Database() as d:
        ok = d.contacts.delete(contact_id)
        d.commit()
    if not ok:
        return jsonify({"error": f"no contact with id {contact_id}"}), 404
    return jsonify({"id": contact_id, "deleted": True})


@app.get("/api/contacts/<int:contact_id>")
def api_contact_detail(contact_id: int):
    with Database() as d:
        row = d.contacts.get(contact_id)
    if not row:
        return jsonify({"error": f"no contact with id {contact_id}"}), 404
    return jsonify(row_to_dict(row))


@app.post("/api/contacts")
def api_contact_add():
    body = request.get_json(silent=True) or {}
    for required in ("company", "name"):
        if not body.get(required):
            return jsonify({"error": f"{required} is required"}), 400
    with Database() as d:
        cid = d.contacts.add(
            company=body["company"],
            name=body["name"],
            title=body.get("title") or None,
            channel=body.get("channel") or None,
            contacted_at=body.get("contacted_at") or None,
            outcome=body.get("outcome") or None,
            follow_up=body.get("follow_up") or None,
            listing_id=body.get("listing_id") or None,
        )
        d.commit()
        row = d.contacts.get(cid)
    return jsonify(row_to_dict(row)), 201


@app.patch("/api/contacts/<int:contact_id>")
def api_contact_update(contact_id: int):
    body = request.get_json(silent=True) or {}
    with Database() as d:
        if not d.contacts.get(contact_id):
            return jsonify({"error": f"no contact with id {contact_id}"}), 404
        fields = {k: body[k] for k in
                  ("outcome", "follow_up", "title", "channel", "name", "company")
                  if body.get(k) is not None}
        if not fields:
            return jsonify({"error": "no updatable fields provided"}), 400
        d.contacts.update(contact_id, **fields)
        d.commit()
        row = d.contacts.get(contact_id)
    return jsonify(row_to_dict(row))


@app.post("/api/actions/ingest")
def api_action_ingest():
    return jsonify(_run_pipeline("ingest", timeout=120))


@app.post("/api/actions/rescore")
def api_action_rescore():
    return jsonify(_run_pipeline("rescore", timeout=60))


@app.post("/api/actions/digest")
def api_action_digest():
    return jsonify(_run_pipeline("digest", timeout=180))


@app.get("/api/actions/schedule")
def api_action_schedule_status():
    return jsonify(_run_cli("schedule", "status", "--json", timeout=30))


@app.post("/api/actions/schedule")
def api_action_schedule_set():
    body = request.get_json(silent=True) or {}
    state = body.get("state")
    if state not in ("on", "off"):
        return jsonify({"error": "state must be 'on' or 'off'"}), 400
    return jsonify(_run_cli("schedule", state, "--json", timeout=30))


@app.get("/api/export.csv")
def api_export_csv():
    with Database() as d:
        rows = d.jobs.query(
            min_score=request.args.get("min_score", type=int),
            status=request.args.get("status") or None,
            limit=10_000,
        )
    config, _ = _safe_load_config()
    local_cities = {c.lower() for c in (config or {}).get("locations", {}).get("local_cities", [])}

    def is_remote(r) -> bool:
        return geo.remote_label(r["city"], r["state"], r["country"]) is not None

    def is_local(r) -> bool:
        return bool(r["city"]) and r["city"].lower() in local_cities

    # Remote-or-local-city rows first (score is already the primary filter — this
    # is a display convenience, not a second gate), score descending within
    # each group.
    rows = sorted(rows, key=lambda r: (0 if (is_remote(r) or is_local(r)) else 1, -r["score"]))

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "score", "title", "department", "company", "city", "state",
                     "country", "remote_flag", "stale", "salary_min", "salary_max",
                     "status", "hiring_manager", "apply_url"])
    for r in rows:
        writer.writerow([r["id"], r["score"], r["title"], r["department"], r["company"],
                         r["city"], r["state"], r["country"], is_remote(r),
                         is_stale(r["posted_at"]), r["salary_min"], r["salary_max"],
                         r["status"], r["hiring_manager"], r["url"]])
    return Response(buf.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=jobagent_export.csv"
    })


def main() -> None:
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
