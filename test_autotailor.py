"""Resume tailoring and gap-analysis tests. Run: python test_autotailor.py

The guarantee under test: a tailored resume contains only words from the base
resume or a summary sentence approved in variants.json. Reordering is allowed;
new wording never is, whatever the job description says.

Builds a small .docx in a temp dir; never touches resume/ or variants.json.
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jobagent import autotailor, resume  # noqa: E402
from jobagent.db import Database  # noqa: E402

CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


LABELS = ["Cloud & Data", "Security", "Leadership"]
BASE_PARAGRAPHS = [
    "Jordan Example",
    "Operations specialist with eight years in IT support. Calm under pressure.",
    "Cloud & Data: AWS, SQL, dashboards",
    "Security: SSO, audits, endpoint management",
    "Leadership: trained a team of five",
    "Certifications: Example Cert",
]
APPROVED = "Security-minded operations specialist with eight years in IT support."
VARIANTS = {
    "base_resume": "base.docx",
    "competency_labels": LABELS,
    "base_summary_first_sentence": "Operations specialist with eight years in IT support.",
    "domains": {
        "security": {"terms": ["zero trust", "siem", "soc 2"],
                     "competency_order": ["Security", "Leadership", "Cloud & Data"],
                     "summary": APPROVED},
        "data": {"terms": ["warehouse", "etl"],
                 "competency_order": ["Cloud & Data", "Security", "Leadership"],
                 "summary": None},
    },
}
# Long enough to count as a usable JD, full of words the resume never uses.
SECURITY_JD = ("We need a zero trust champion to own our SIEM rollout and SOC 2 audit. "
               "Must have quantum blockchain wizardry and ten years of Kubernetes. ") * 6


def paragraphs(path):
    return [p.text for p in Document(str(path)).paragraphs if p.text.strip()]


def sandbox(fn):
    """Point autotailor at a temp root with a base resume, variants and DB."""
    def run():
        saved = (autotailor.ROOT, autotailor.VARIANTS_PATH, autotailor.TAILORED_DIR,
                 autotailor.Database)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            doc = Document()
            for i, text in enumerate(BASE_PARAGRAPHS):
                p = doc.add_paragraph()
                label, sep, rest = text.partition(": ")
                if sep and 2 <= i:  # bold "Label:" lead run, like a real resume
                    p.add_run(label + ": ").bold = True
                    p.add_run(rest)
                else:
                    p.add_run(text)
            doc.save(str(tmp / "base.docx"))
            (tmp / "variants.json").write_text(json.dumps(VARIANTS), encoding="utf-8")
            db = tmp / "t.db"
            autotailor.ROOT = tmp
            autotailor.VARIANTS_PATH = tmp / "variants.json"
            autotailor.TAILORED_DIR = tmp / "tailored"
            autotailor.Database = lambda *a, **k: Database(db)
            try:
                fn(tmp, db)
            finally:
                (autotailor.ROOT, autotailor.VARIANTS_PATH, autotailor.TAILORED_DIR,
                 autotailor.Database) = saved
    run.__name__ = fn.__name__
    return run


def add_listing(db, description, company="Acme", status="new"):
    with Database(db) as d:
        jid = d.jobs.upsert({"source": "manual", "company": company, "title": "Analyst",
                             "location": None, "url": f"https://x.test/{company}/{status}",
                             "description": description, "posted_at": None})
        d.jobs.set_status(jid, status)
        d.commit()
    return jid


def quiet(fn, *args):
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


# ---------- the no-new-claims guarantee ----------

@check
@sandbox
def tailoring_only_reorders_and_uses_approved_text(tmp, db):
    jid = add_listing(db, SECURITY_JD)
    out = quiet(autotailor.generate, jid)
    got, base = paragraphs(out), paragraphs(tmp / "base.docx")

    expected_summary = base[1].replace(VARIANTS["base_summary_first_sentence"], APPROVED)
    assert sorted(got) == sorted([base[0], expected_summary, *base[2:]]), (
        "tailored resume must hold exactly the base paragraphs, summary swapped "
        f"for the approved sentence and nothing else:\n{got}")

    allowed = set(" ".join(base + [APPROVED]).lower().split())
    invented = set(" ".join(got).lower().split()) - allowed
    assert not invented, f"words not in the base resume or variants: {invented}"
    for jd_only in ("quantum", "blockchain", "kubernetes", "siem"):
        assert jd_only not in " ".join(got).lower(), f"JD word {jd_only!r} leaked in"

    order = [p.split(":")[0] for p in got if ":" in p]
    assert order == ["Security", "Leadership", "Cloud & Data", "Certifications"], order
    with Database(db) as d:
        assert d.jobs.get(jid)["resume_path"] == str(out)


@check
@sandbox
def a_domain_without_an_approved_summary_keeps_the_base_summary(tmp, db):
    jid = add_listing(db, "We run an ETL pipeline into our warehouse. " * 12)
    got = paragraphs(quiet(autotailor.generate, jid))
    assert got[1] == BASE_PARAGRAPHS[1], got[1]


@check
@sandbox
def no_usable_job_description_means_an_exact_copy(tmp, db):
    jid = add_listing(db, "Short blurb.")
    out = quiet(autotailor.generate, jid)
    assert out.read_bytes() == (tmp / "base.docx").read_bytes()


@check
@sandbox
def an_unrecognised_resume_layout_is_left_untouched(tmp, db):
    xml = "<w:p><w:t>Nothing that looks like a competency line</w:t></w:p>"
    assert autotailor._reorder_competencies(xml, ["Security"], LABELS) == xml
    # A summary sentence that isn't in the document is never forced in.
    assert autotailor._swap_summary(xml, APPROVED, "Not present.") == xml


@check
def classify_picks_the_domain_with_most_term_hits():
    assert autotailor.classify(SECURITY_JD, VARIANTS)[0] == "security"
    assert autotailor.classify("We build ETL into a warehouse.", VARIANTS) == ("data", 2)
    # "etl" must match as a word, not inside "kettle".
    assert autotailor.classify("Kettle repair.", VARIANTS) == ("devtools", 0)


# ---------- retention ----------

@check
@sandbox
def purge_deletes_old_files_but_keeps_what_was_applied_with(tmp, db):
    sent = add_listing(db, SECURITY_JD, company="Sent", status="applied")
    stale = add_listing(db, SECURITY_JD, company="Stale")
    fresh = add_listing(db, SECURITY_JD, company="Fresh")
    paths = {jid: quiet(autotailor.generate, jid) for jid in (sent, stale, fresh)}
    with Database(db) as d:  # generate() ran after set_status; re-mark as applied
        d.jobs.set_status(sent, "applied")
        d.commit()
    old = time.time() - (autotailor.RETENTION_DAYS + 1) * 86400
    for jid in (sent, stale):
        os.utime(paths[jid], (old, old))

    assert autotailor.purge_old() == 1
    assert paths[sent].exists(), "the resume you applied with is the record; keep it"
    assert not paths[stale].exists()
    assert paths[fresh].exists()
    with Database(db) as d:
        assert d.jobs.get(stale)["resume_path"] is None
        assert d.jobs.get(sent)["resume_path"] == str(paths[sent])


# ---------- gap analysis (Tailor button) ----------

@check
def analyze_splits_jd_terms_by_resume_evidence():
    jd = ("Own SQL reporting and Tableau dashboards. SQL daily. "
          "Partner with finance on forecasting. Tableau experience a plus.")
    result = resume.analyze("Built Tableau dashboards on SQL data.", jd)
    matched = [t for t, _ in result["matched"]]
    missing = [t for t, _ in result["missing"]]
    assert "sql" in matched and "tableau" in matched, matched
    assert "forecasting" in missing, "vocab terms count even when mentioned once"
    assert 0 < result["coverage"] < 1


@check
def analyze_ignores_boilerplate_and_honours_a_custom_vocab():
    jd = "Salary range 120,000 120,000. Equal opportunity employer. Phlebotomy required."
    result = resume.analyze("", jd, vocab={"phlebotomy"})
    terms = [t for t, _ in result["missing"]]
    assert terms == ["phlebotomy"], terms


@check
def has_term_matches_spaces_or_hyphens_and_whole_words():
    assert resume.has_term("cross functional", "a cross-functional lead")
    assert not resume.has_term("sql", "nosqlite")


@check
def read_docx_includes_table_text():
    with tempfile.TemporaryDirectory() as tmp:
        doc = Document()
        doc.add_paragraph("Summary line")
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Skill in a table"
        path = Path(tmp) / "r.docx"
        doc.save(str(path))
        assert resume.read_docx(path) == "Summary line\nSkill in a table"


def main() -> int:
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
