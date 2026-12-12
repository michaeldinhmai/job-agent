"""Replies from employers, follow-up reminders and quick facts from postings.
Run: python tests/test_reminders.py
"""

import tempfile
from pathlib import Path

from support import check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import facts, replies, webapp  # noqa: E402
from jobagent.db import Database  # noqa: E402

JOBS = [{"id": 1, "company": "Contoso Demo, Inc.", "title": "Support Lead", "status": "applied", "applied_at": "2026-12-01"},
        {"id": 2, "company": "Contoso Demo", "title": "Account Manager", "status": "applied", "applied_at": "2026-12-03"},
        {"id": 3, "company": "Fabrikam", "title": "Analyst", "status": "interviewing", "applied_at": "2026-11-01"},
        {"id": 4, "company": "AB", "title": "Analyst", "status": "applied", "applied_at": "2026-11-01"}]


@check
def reply_wording_maps_to_the_right_status():
    cases = {
        ("Your application", "Thank you for applying. If selected, we'll reach out to schedule an interview."): "applied",
        ("Next steps", "We'd like to schedule a call. Please send your availability."): "interviewing",
        ("Update", "Thank you for interviewing. We have decided to move forward with other candidates."): "rejected",
        ("Good news", "We are pleased to extend an offer of employment."): "offer",
        ("Update", "Unfortunately the position has been filled."): "rejected",
        ("Newsletter", "Read our engineering blog."): None,
    }
    for (subject, body), want in cases.items():
        got = replies.classify(subject, body)
        assert (got and got[0]) == want, (body, got)


@check
def replies_match_by_sender_domain_or_subject_never_short_names():
    assert replies.match_job("Contoso Demo Recruiting <a@ats.example>", "Hi", JOBS)["id"] == 2  # latest application
    assert replies.match_job("x <a@ats.example>", "Your Support Lead application at Contoso Demo", JOBS)["id"] == 1
    assert replies.match_job("Talent <jobs@fabrikam.com>", "Hello", JOBS)["id"] == 3
    assert replies.match_job("x <a@ab.example>", "AB testing results", JOBS) is None
    assert replies.match_job("x <a@b.example>", "Weekly news", JOBS) is None


@check
def replies_never_move_a_job_backwards():
    raw = (b"From: Fabrikam Talent <t@fabrikam.com>\r\nSubject: Thanks\r\n\r\n"
           b"Thank you for applying to Fabrikam.")
    assert replies.read(raw, JOBS) is None  # already interviewing: "applied" would go backwards
    raw = raw.replace(b"Thank you for applying to Fabrikam.", b"We regret to inform you we won't proceed.")
    assert replies.read(raw, JOBS)["status"] == "rejected"


@check
def posting_facts_keep_their_sentence():
    d = ("Requirements: 3-5 years of support experience. Bachelor's degree or equivalent experience. "
         "Travel up to 20% to customer sites. We are unable to sponsor visas. "
         "Hybrid role, in office 3 days per week. Secret clearance required. This is a full-time position.")
    got = {f["label"]: f["value"] for f in facts.extract(d)}
    assert got == {"Experience": "3–5 years", "Degree": "Bachelor's or equivalent experience",
                   "Travel": "Up to 20%", "Clearance": "Secret clearance", "Visa sponsorship": "Not offered",
                   "Where": "In office 3 days a week", "Job type": "Full time"}, got
    assert all(f["quote"] for f in facts.extract(d))
    assert facts.extract("") == [] and facts.extract(None) == []
    assert {f["label"]: f["value"] for f in facts.extract("Fully remote. 5+ years experience.")} == \
        {"Experience": "5+ years", "Where": "Remote"}


@check
def follow_up_reminders_reset_on_any_activity_and_respect_settings():
    with tempfile.TemporaryDirectory() as tmp:
        real = webapp.Database, webapp.cli.load_config
        config = {"follow_up_days": 14}
        webapp.Database = lambda *a, **k: Database(Path(tmp) / "t.db")
        webapp.cli.load_config = lambda *a, **k: config
        try:
            client = webapp.app.test_client()
            with Database(Path(tmp) / "t.db") as d:
                for i in (1, 2):
                    d.jobs.upsert({"source": "manual", "company": f"Co{i}", "title": "Analyst", "location": "",
                                   "url": f"https://example.test/{i}", "description": "", "posted_at": None})
                    d.jobs.set_status(i, "applied")
                d.conn.execute("UPDATE jobs SET applied_at = '2026-01-01T00:00:00+00:00'")
                d.conn.execute("UPDATE job_events SET at = '2026-01-01T00:00:00+00:00'")
                d.jobs.set_next_step(2, "Phone screen", "2999-01-01")  # something scheduled: no nag
                d.commit()
            r = client.get("/api/reminders").get_json()
            assert [f["id"] for f in r["follow_ups"]] == [1] and r["follow_up_days"] == 14, r
            assert [j["id"] for j in client.get("/api/pipeline").get_json()["jobs"] if j["follow_up"]] == [1]

            client.post("/api/jobs/1/notes", json={"text": "Followed up"})
            assert client.get("/api/reminders").get_json()["follow_ups"] == []

            with Database(Path(tmp) / "t.db") as d:
                d.conn.execute("UPDATE job_events SET at = '2026-01-01T00:00:00+00:00'")
                d.commit()
            config["follow_up_days"] = 0
            assert client.get("/api/reminders").get_json()["follow_ups"] == []  # 0 turns them off
        finally:
            webapp.Database, webapp.cli.load_config = real


@check
def job_detail_includes_facts():
    with tempfile.TemporaryDirectory() as tmp:
        real = webapp.Database
        webapp.Database = lambda *a, **k: Database(Path(tmp) / "t.db")
        try:
            with Database(Path(tmp) / "t.db") as d:
                d.jobs.upsert({"source": "manual", "company": "Co", "title": "Analyst", "location": "",
                               "url": "https://example.test/1", "description": "Travel up to 10%.", "posted_at": None})
                d.commit()
            j = webapp.app.test_client().get("/api/jobs/1").get_json()
            assert j["facts"] == [{"label": "Travel", "value": "Up to 10%", "quote": "Travel up to 10%."}], j["facts"]
        finally:
            webapp.Database = real


if __name__ == "__main__":
    main()
