"""SQLite storage for scraped listings.

`Database` owns the connection and schema; `.jobs` and `.contacts` are
repository objects that group the operations for each table. Callers get one
`Database` per unit of work:

    with Database() as d:
        d.jobs.set_status(634, "applied")
        d.commit()
"""

from __future__ import annotations

import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import locations as geo
from . import salary as sal



def _data_dir() -> Path:
    """Where your settings, listings and resume live: the project folder when
    run from source, or a per-user folder in the installed Windows app (whose
    own files are read-only). JOB_AGENT_HOME overrides both."""
    if os.environ.get("JOB_AGENT_HOME"):
        return Path(os.environ["JOB_AGENT_HOME"])
    if getattr(sys, "frozen", False):
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "job-agent"
    return Path(__file__).resolve().parent.parent


ROOT = _data_dir()
# Where the *.example.json templates ship: inside the installed app's bundle,
# or the project folder when run from source.
BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
DB_PATH = ROOT / "jobs.db"

STATUSES = ("new", "shortlist", "applied", "interviewing", "offer", "ignored", "rejected")
# Statuses that mean you've engaged with a listing: never hidden by the score
# filter, and shown on the dashboard's Pipeline board.
ENGAGED = ("shortlist", "applied", "interviewing", "offer")

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,
    company     TEXT,
    title       TEXT NOT NULL,
    location    TEXT,
    url         TEXT NOT NULL UNIQUE,
    description TEXT,
    posted_at   TEXT,
    first_seen  TEXT NOT NULL,
    score       INTEGER NOT NULL DEFAULT 0,
    reasons     TEXT,
    status      TEXT NOT NULL DEFAULT 'new',
    applied_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_score  ON jobs(score DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);

CREATE TABLE IF NOT EXISTS contacts (
    id           INTEGER PRIMARY KEY,
    company      TEXT NOT NULL,
    name         TEXT NOT NULL,
    title        TEXT,
    channel      TEXT,
    contacted_at TEXT NOT NULL,
    outcome      TEXT,
    follow_up    TEXT,
    listing_id   INTEGER REFERENCES jobs(id),
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contacts_company ON contacts(company);

-- An application's history: status changes (logged automatically) and the
-- notes you add ("recruiter call went well", "sent thank-you email").
CREATE TABLE IF NOT EXISTS job_events (
    id     INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id),
    at     TEXT NOT NULL,
    kind   TEXT NOT NULL CHECK (kind IN ('status', 'note')),
    text   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_job_events_job ON job_events(job_id);

-- Status moves suggested by replies from employers ("we'd like to schedule
-- an interview"). The user accepts or dismisses each; nothing moves alone.
CREATE TABLE IF NOT EXISTS status_suggestions (
    id         INTEGER PRIMARY KEY,
    job_id     INTEGER NOT NULL REFERENCES jobs(id),
    status     TEXT NOT NULL,
    evidence   TEXT NOT NULL,
    subject    TEXT,
    sender     TEXT,
    message_id TEXT NOT NULL,
    state      TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'accepted', 'dismissed')),
    created_at TEXT NOT NULL,
    UNIQUE (message_id, job_id)
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JobRepository:
    """CRUD and queries over the `jobs` table."""

    # Whitelist, not user input: SQLite can't parameterize column names, so
    # any dynamic-column query must check against a fixed set like this one
    # rather than interpolating a caller-supplied string directly.
    _FILTER_COLUMNS = ("company", "state", "source")

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def upsert(self, job: dict) -> int | None:
        """Insert a listing. Returns its new id, or None if the url was already seen.

        Existing rows keep their status so a re-ingest never resurrects
        something already applied to or ignored.
        """
        city, state, country = geo.parse_us_location(job.get("location"))
        salary_min, salary_max = sal.parse_salary(job.get("description"))
        cur = self.conn.execute(
            """
            INSERT INTO jobs (source, company, title, department, location, url,
                              description, posted_at, first_seen, city, state, country,
                              salary_min, salary_max)
            VALUES (:source, :company, :title, :department, :location, :url,
                    :description, :posted_at, :first_seen, :city, :state, :country,
                    :salary_min, :salary_max)
            ON CONFLICT(url) DO NOTHING
            """,
            {"department": "", **job, "first_seen": now(), "city": city, "state": state,
             "country": country, "salary_min": salary_min, "salary_max": salary_max},
        )
        return cur.lastrowid if cur.rowcount > 0 else None

    def backfill_locations(self) -> int:
        """(Re-)parse city/state/country from the raw `location` text for every row.

        Safe to re-run: overwrites city/state/country from the current
        parser, never touches the raw `location` field itself.
        """
        rows = self.conn.execute("SELECT id, location FROM jobs").fetchall()
        for row in rows:
            city, state, country = geo.parse_us_location(row["location"])
            self.conn.execute(
                "UPDATE jobs SET city = ?, state = ?, country = ? WHERE id = ?",
                (city, state, country, row["id"]),
            )
        self.conn.commit()
        return len(rows)

    def backfill_salaries(self) -> int:
        """(Re-)parse salary_min/salary_max from the description for every row.

        Safe to re-run: overwrites salary_min/salary_max from the current
        parser, never touches the raw `description` field itself.
        """
        rows = self.conn.execute("SELECT id, description FROM jobs").fetchall()
        for row in rows:
            salary_min, salary_max = sal.parse_salary(row["description"])
            self.conn.execute(
                "UPDATE jobs SET salary_min = ?, salary_max = ? WHERE id = ?",
                (salary_min, salary_max, row["id"]),
            )
        self.conn.commit()
        return len(rows)

    def set_score(self, job_id: int, score: int, reasons: str) -> None:
        self.conn.execute(
            "UPDATE jobs SET score = ?, reasons = ? WHERE id = ?", (score, reasons, job_id)
        )

    def set_status(self, job_id: int, status: str) -> None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        row = self.conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row or row["status"] == status:
            return
        applied = now() if status == "applied" else None
        self.conn.execute(
            "UPDATE jobs SET status = ?, applied_at = COALESCE(?, applied_at) WHERE id = ?",
            (status, applied, job_id),
        )
        self._log(job_id, "status", status)

    def _log(self, job_id: int, kind: str, text: str) -> int:
        return self.conn.execute("INSERT INTO job_events (job_id, at, kind, text) VALUES (?, ?, ?, ?)",
                                 (job_id, now(), kind, text)).lastrowid

    def add_note(self, job_id: int, text: str) -> int:
        return self._log(job_id, "note", text)

    def delete_note(self, job_id: int, event_id: int) -> bool:
        """Notes can be deleted; status history can't."""
        return self.conn.execute("DELETE FROM job_events WHERE id = ? AND job_id = ? AND kind = 'note'",
                                 (event_id, job_id)).rowcount > 0

    def timeline(self, job_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT id, at, kind, text FROM job_events WHERE job_id = ? "
                                 "ORDER BY at DESC, id DESC", (job_id,)).fetchall()

    def set_next_step(self, job_id: int, text: str | None, date: str | None) -> None:
        self.conn.execute("UPDATE jobs SET next_step = ?, next_step_at = ? WHERE id = ?",
                          (text, date, job_id))

    def funnel_rows(self) -> list[sqlite3.Row]:
        """Every listing you applied to, with the furthest stage it reached.
        Status history counts, so an interview that ended in a rejection still
        counts as an interview. Applications from before history was kept only
        know their current status."""
        return self.conn.execute("""
            SELECT j.source, j.score, j.status,
                   EXISTS (SELECT 1 FROM job_events e WHERE e.job_id = j.id AND e.kind = 'status'
                           AND e.text IN ('interviewing', 'offer')) AS had_interview,
                   EXISTS (SELECT 1 FROM job_events e WHERE e.job_id = j.id AND e.kind = 'status'
                           AND e.text = 'offer') AS had_offer
            FROM jobs j WHERE j.applied_at IS NOT NULL
        """).fetchall()

    def set_hiring_manager(self, job_id: int, name: str | None) -> None:
        self.conn.execute("UPDATE jobs SET hiring_manager = ? WHERE id = ?", (name, job_id))

    def set_resume_path(self, job_id: int, path: str | None) -> None:
        self.conn.execute("UPDATE jobs SET resume_path = ? WHERE id = ?", (path, job_id))

    def query(
        self,
        *,
        min_score: int | None = None,
        status: str | None = None,
        q: str | None = None,
        company: str | None = None,
        state: str | None = None,
        source: str | None = None,
        has_hiring_manager: bool | None = None,
        limit: int = 25,
    ) -> list[sqlite3.Row]:
        sql = "SELECT * FROM jobs WHERE 1=1"
        params: list = []
        if min_score is not None:
            # A listing you've already engaged with is never hidden by a score
            # threshold. You apply to things the rules would reject — a role
            # outside the commute radius, a referral, a reach — and losing
            # track of what you applied to is far worse than a couple of extra
            # rows. Without this, filtering the dashboard by status='applied'
            # returns nothing at all, since the default score filter is ANDed
            # with it.
            sql += f" AND (score >= ? OR status IN ({','.join('?' * len(ENGAGED))}))"
            params += [min_score, *ENGAGED]
        if status:
            sql += " AND status = ?"
            params.append(status)
        if q:
            sql += " AND (title LIKE ? OR company LIKE ?)"
            like = f"%{q}%"
            params += [like, like]
        if company:
            sql += " AND company = ?"
            params.append(company)
        if state:
            sql += " AND state = ?"
            params.append(state)
        if source:
            sql += " AND source = ?"
            params.append(source)
        if has_hiring_manager is True:
            sql += " AND hiring_manager IS NOT NULL AND hiring_manager != ''"
        elif has_hiring_manager is False:
            sql += " AND (hiring_manager IS NULL OR hiring_manager = '')"
        sql += " ORDER BY score DESC, first_seen DESC LIMIT ?"
        params.append(limit)
        return self.conn.execute(sql, params).fetchall()

    def by_statuses(self, statuses) -> list[sqlite3.Row]:
        marks = ",".join("?" * len(statuses))
        return self.conn.execute(
            f"SELECT * FROM jobs WHERE status IN ({marks}) ORDER BY score DESC", tuple(statuses)
        ).fetchall()

    def get(self, job_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()

    def add_suggestion(self, s: dict) -> bool:
        """Store a suggestion from an email; False if that email was already read."""
        return self.conn.execute(
            "INSERT OR IGNORE INTO status_suggestions (job_id, status, evidence, subject, sender, "
            "message_id, created_at) VALUES (:job_id, :status, :evidence, :subject, :sender, :message_id, :at)",
            {**s, "at": now()}).rowcount > 0

    def pending_suggestions(self) -> list[sqlite3.Row]:
        """Open suggestions that still make sense for the job's current status."""
        return self.conn.execute("""
            SELECT s.*, j.title, j.company, j.status AS current_status FROM status_suggestions s
            JOIN jobs j ON j.id = s.job_id WHERE s.state = 'pending' AND j.status != s.status
            ORDER BY s.created_at DESC, s.id DESC""").fetchall()

    def resolve_suggestion(self, suggestion_id: int, accept: bool) -> sqlite3.Row | None:
        row = self.conn.execute("SELECT * FROM status_suggestions WHERE id = ? AND state = 'pending'",
                                (suggestion_id,)).fetchone()
        if not row:
            return None
        self.conn.execute("UPDATE status_suggestions SET state = ? WHERE id = ?",
                          ("accepted" if accept else "dismissed", suggestion_id))
        if accept:
            self.set_status(row["job_id"], row["status"])
            self.add_note(row["job_id"], f"Moved to {row['status']} from an email: {row['subject'] or row['evidence']}")
        return row

    def follow_ups(self, days: int) -> list[dict]:
        """Applied or interviewing jobs with no activity (applying, a status
        change or a note) for `days` days and no upcoming next step, quietest
        first. 0 days turns this off."""
        if days <= 0:
            return []
        rows = self.conn.execute("""
            SELECT j.id, j.title, j.company, j.status,
                   MAX(COALESCE(j.applied_at, ''),
                       COALESCE((SELECT MAX(e.at) FROM job_events e WHERE e.job_id = j.id), '')) AS last_activity
            FROM jobs j WHERE j.status IN ('applied', 'interviewing')
              AND (j.next_step_at IS NULL OR j.next_step_at = '' OR j.next_step_at < date('now'))
            """).fetchall()
        out = []
        for r in rows:
            try:
                last = datetime.fromisoformat(r["last_activity"])
            except ValueError:
                continue
            quiet = (datetime.now(timezone.utc) - (last if last.tzinfo else last.replace(tzinfo=timezone.utc))).days
            if quiet >= days:
                out.append({"id": r["id"], "title": r["title"], "company": r["company"],
                             "status": r["status"], "days_quiet": quiet})
        return sorted(out, key=lambda j: -j["days_quiet"])

    def delete(self, job_id: int) -> bool:
        self.conn.execute("DELETE FROM status_suggestions WHERE job_id = ?", (job_id,))
        self.conn.execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
        cur = self.conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        return cur.rowcount > 0

    def counts(self) -> dict[str, int]:
        rows = self.conn.execute("SELECT status, COUNT(*) c FROM jobs GROUP BY status")
        return {r["status"]: r["c"] for r in rows}

    def filter_options(self) -> dict[str, list[str]]:
        """Distinct values for each filterable column, for populating dropdowns."""
        return {col: self._distinct(col) for col in self._FILTER_COLUMNS}

    def _distinct(self, col: str) -> list[str]:
        if col not in self._FILTER_COLUMNS:
            raise ValueError(f"{col!r} is not a whitelisted filter column")
        rows = self.conn.execute(
            f"SELECT DISTINCT {col} FROM jobs WHERE {col} IS NOT NULL AND {col} != '' "
            f"ORDER BY {col} COLLATE NOCASE"
        ).fetchall()
        return [r[0] for r in rows]


class ContactRepository:
    """CRUD and queries over the `contacts` table."""

    _UPDATABLE_FIELDS = ("outcome", "follow_up", "title", "channel", "name", "company")

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def add(
        self,
        *,
        company: str,
        name: str,
        title: str | None = None,
        channel: str | None = None,
        contacted_at: str | None = None,
        outcome: str | None = None,
        follow_up: str | None = None,
        listing_id: int | None = None,
    ) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO contacts (company, name, title, channel, contacted_at,
                                  outcome, follow_up, listing_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (company, name, title, channel, contacted_at or now()[:10],
             outcome, follow_up, listing_id, now()),
        )
        return cur.lastrowid

    def list(
        self, *, company: str | None = None, channel: str | None = None
    ) -> list[sqlite3.Row]:
        sql = "SELECT * FROM contacts WHERE 1=1"
        params: list = []
        if company:
            sql += " AND company LIKE ?"
            params.append(f"%{company}%")
        if channel:
            sql += " AND channel = ?"
            params.append(channel)
        sql += " ORDER BY contacted_at DESC"
        return self.conn.execute(sql, params).fetchall()

    def get(self, contact_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM contacts WHERE id = ?", (contact_id,)
        ).fetchone()

    def update(self, contact_id: int, **fields) -> None:
        sets, params = [], []
        for k, v in fields.items():
            if k in self._UPDATABLE_FIELDS and v is not None:
                sets.append(f"{k} = ?")
                params.append(v)
        if not sets:
            return
        params.append(contact_id)
        self.conn.execute(f"UPDATE contacts SET {', '.join(sets)} WHERE id = ?", params)

    def delete(self, contact_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
        return cur.rowcount > 0

    def channel_options(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT DISTINCT channel FROM contacts WHERE channel IS NOT NULL AND channel != '' "
            "ORDER BY channel COLLATE NOCASE"
        ).fetchall()
        return [r[0] for r in rows]


class Database:
    """Owns the connection and schema migrations; exposes `.jobs` / `.contacts`."""

    def __init__(self, path: Path = DB_PATH):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self._migrate()
        self.jobs = JobRepository(self.conn)
        self.contacts = ContactRepository(self.conn)

    def _migrate(self) -> None:
        self.conn.executescript(SCHEMA)
        # The dashboard opens several connections at once on first load, so the
        # column check and the ALTERs happen under one write lock; otherwise two
        # connections can both see a column missing and both try to add it.
        self.conn.execute("BEGIN IMMEDIATE")
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(jobs)")}
        added = [
            # (column, type), oldest first: per-listing tailored resume (2026-07-26),
            # hiring manager (2026-07-30), structured location (2026-07-30),
            # salary range parsed from the JD (2026-07-31), ATS department (2026-07-31),
            # next step on an application, e.g. "Phone screen" on a date (2026-12-09).
            (c, t) for c, t in (("resume_path", "TEXT"), ("hiring_manager", "TEXT"),
                                ("city", "TEXT"), ("state", "TEXT"), ("country", "TEXT"),
                                ("salary_min", "INTEGER"), ("salary_max", "INTEGER"),
                                ("department", "TEXT"), ("next_step", "TEXT"),
                                ("next_step_at", "TEXT"))
            if c not in cols
        ]
        for col, typ in added:
            self.conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} {typ}")
        self.conn.commit()
        names = {c for c, _ in added}
        if "city" in names:
            JobRepository(self.conn).backfill_locations()
        if "department" in names:
            JobRepository(self.conn).backfill_salaries()

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
