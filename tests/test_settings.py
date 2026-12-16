"""Settings API tests (setup screen + Settings tab). Run: python tests/test_settings.py

Runs against copies of the .example.json templates in a temp dir — it never
reads or writes the real config.json / profile.json.
"""

import json
import shutil
import tempfile
from pathlib import Path

from support import ROOT, check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import webapp  # noqa: E402


def with_temp_settings(fn):
    def run():
        real_config, real_profile = webapp.cli.CONFIG_PATH, webapp.PROFILE_PATH
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for name in ("config.example.json", "profile.example.json"):
                shutil.copy(ROOT / name, tmp / name)
            webapp.cli.CONFIG_PATH = tmp / "config.json"
            webapp.PROFILE_PATH = tmp / "profile.json"
            try:
                fn(tmp, webapp.app.test_client())
            finally:
                webapp.cli.CONFIG_PATH, webapp.PROFILE_PATH = real_config, real_profile
    run.__name__ = fn.__name__
    return run


@check
@with_temp_settings
def first_run_starts_blank(tmp, client):
    s = client.get("/api/settings").get_json()
    assert s["configured"] is False
    values = {f"{f['file']}.{f['path']}": f["value"] for f in s["fields"]}
    assert "example" not in json.dumps(values), "example placeholders leaked into the form"
    assert values["profile.email"] == "" and values["profile.name.first"] == ""
    assert values["config.keywords.boost"] == {"senior": -3}, "real defaults should survive"
    assert not (tmp / "config.json").exists(), "GET must not write anything"


@check
@with_temp_settings
def save_writes_fields_and_keeps_the_rest(tmp, client):
    r = client.put("/api/settings", json={
        "config": {"titles.include": [" solutions engineer ", ""],
                   "keywords.boost": {"api": 3, "senior": -2}, "min_score": 7,
                   "sources.remoteok": True},
        "profile": {"email": "a@b.co", "questions.require_sponsorship": "Yes",
                    "resume_path": str(tmp / "missing.docx")},
    })
    assert r.status_code == 200, r.get_json()
    warnings = r.get_json()["warnings"]
    assert any("Resume file not found" in w for w in warnings)
    assert any("Re-rank jobs" in w for w in warnings)

    config = json.loads((tmp / "config.json").read_text(encoding="utf-8"))
    assert config["titles"]["include"] == ["solutions engineer"]
    assert config["keywords"]["boost"] == {"api": 3, "senior": -2}
    assert config["min_score"] == 7 and config["sources"]["remoteok"] is True
    assert "role_families" in config and "_comment" in config, "non-form keys must be kept"
    profile = json.loads((tmp / "profile.json").read_text(encoding="utf-8"))
    assert profile["email"] == "a@b.co"
    assert profile["questions"]["require_sponsorship"] == "Yes"
    assert profile["phone"]["country_code"] == "+1", "non-form keys must be kept"
    assert client.get("/api/settings").get_json()["configured"] is True


@check
@with_temp_settings
def bad_input_is_rejected_and_nothing_written(tmp, client):
    for payload in (
        {"config": {"min_score": "ten"}},
        {"config": {"keywords.boost": {"api": 1.5}}},
        {"config": {"titles.include": "not a list"}},
        {"profile": {"questions.require_sponsorship": "Maybe"}},
        {"config": {"sources.comeet": []}},  # not form-editable
        {"profile": {"../../etc": "x"}},
    ):
        r = client.put("/api/settings", json=payload)
        assert r.status_code == 400, (payload, r.get_json())
    assert not (tmp / "config.json").exists() and not (tmp / "profile.json").exists()


@check
@with_temp_settings
def workday_sites_show_as_lines_and_keep_their_options(tmp, client):
    client.put("/api/settings", json={"config": {"titles.include": ["analyst"]}, "profile": {}})
    config = json.loads((tmp / "config.json").read_text(encoding="utf-8"))
    config["sources"]["workday"] = [{"tenant": "contoso", "wd": 5, "site": "Careers", "search": "analyst"}]
    (tmp / "config.json").write_text(json.dumps(config), encoding="utf-8")
    values = {f["path"]: f["value"] for f in client.get("/api/settings").get_json()["fields"]}
    assert values["sources.workday"] == ["contoso.wd5/Careers"]
    r = client.put("/api/settings", json={"config": {"sources.workday": [
        "contoso.wd5/Careers", "fabrikam.wd1/External"]}, "profile": {}})
    assert r.status_code == 200, r.get_json()
    saved = json.loads((tmp / "config.json").read_text(encoding="utf-8"))["sources"]["workday"]
    assert saved == [{"tenant": "contoso", "wd": 5, "site": "Careers", "search": "analyst"},
                     "fabrikam.wd1/External"], saved


@check
@with_temp_settings
def cross_origin_save_is_blocked(tmp, client):
    r = client.put("/api/settings", json={"profile": {"email": "x@y.z"}},
                   headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert not (tmp / "profile.json").exists()


@check
@with_temp_settings
def resume_upload_saves_docx_and_sets_the_path(tmp, client):
    import io
    from docx import Document

    real = webapp.RESUME_UPLOAD
    webapp.RESUME_UPLOAD = tmp / "resume" / "resume.docx"
    try:
        doc = Document()
        doc.add_paragraph("Jordan Example")
        doc.add_paragraph("Managed a support team of 6 and cut response time by 30%.")
        buf = io.BytesIO()
        doc.save(buf)

        def upload(data, name):
            return client.post("/api/resume", data={"file": (io.BytesIO(data), name)},
                               content_type="multipart/form-data")

        r = upload(buf.getvalue(), "My Resume.docx")
        assert r.status_code == 200, r.get_json()
        assert r.get_json()["words"] == 14, r.get_json()
        profile = json.loads((tmp / "profile.json").read_text(encoding="utf-8"))
        assert profile["resume_path"] == str(webapp.RESUME_UPLOAD)
        assert webapp._resume_text()[0].startswith("Jordan Example")

        before = webapp.RESUME_UPLOAD.read_bytes()
        assert upload(b"not a docx", "resume.docx").status_code == 400
        assert upload(buf.getvalue(), "resume.pdf").status_code == 400
        assert webapp.RESUME_UPLOAD.read_bytes() == before  # a bad upload keeps the old resume
        assert client.post("/api/resume", data={"file": (io.BytesIO(buf.getvalue()), "r.docx")},
                           content_type="multipart/form-data",
                           headers={"Origin": "https://evil.example"}).status_code == 403
    finally:
        webapp.RESUME_UPLOAD = real


@check
@with_temp_settings
def tailored_resume_uses_only_approved_changes_to_real_lines(tmp, client):
    from docx import Document

    from jobagent import autotailor, resume
    from jobagent.db import Database

    base = tmp / "resume.docx"
    doc = Document()
    doc.add_paragraph("Jordan Example")
    p = doc.add_paragraph("", style="List Bullet")
    p.add_run("Managed a support team of 6 ").bold = True
    p.add_run("and cut response time by 30%.")
    doc.add_paragraph("Built weekly reports in Excel. Trained new hires.")
    doc.save(base)
    (tmp / "profile.json").write_text(json.dumps({"resume_path": str(base)}), encoding="utf-8")

    real = webapp.Database, autotailor.TAILORED_DIR
    webapp.Database = lambda *a, **k: Database(tmp / "t.db")
    autotailor.TAILORED_DIR = tmp / "tailored"
    try:
        with Database(tmp / "t.db") as d:
            jid = d.jobs.upsert({"source": "manual", "url": "https://x.test/1", "title": "Support Lead",
                                 "company": "Acme Co", "location": None, "description": "d",
                                 "posted_at": None})
            d.commit()

        def save(changes):
            return client.post(f"/api/jobs/{jid}/tailored-resume", json={"changes": changes})

        assert save([]).status_code == 400
        r = save([{"original": "Ran a Kubernetes platform", "replacement": "x"}])
        assert r.status_code == 400 and "Couldn't find" in r.get_json()["error"]
        r = save([{"original": "Built weekly reports in Excel.", "replacement": "Built reports for 50 clients."}])
        assert r.status_code == 400 and "50 isn't on your resume" in r.get_json()["error"], r.get_json()
        assert not autotailor.TAILORED_DIR.exists() or not any(autotailor.TAILORED_DIR.iterdir())

        r = save([
            {"original": "Managed a support team of 6 and cut response time by 30%.",
             "replacement": "Led a 6-person support team and cut response time by 30%."},
            {"original": "Built weekly reports in Excel.", "replacement": "Reported weekly metrics in Excel."},
        ])
        assert r.status_code == 200, r.get_json()
        out = autotailor.TAILORED_DIR / "1_Acme_Co.docx"
        text = resume.read_docx(out)
        assert "Led a 6-person support team and cut response time by 30%." in text, text
        assert "Reported weekly metrics in Excel. Trained new hires." in text, text
        assert "Managed a support team" not in text
        tailored = Document(str(out))
        assert tailored.paragraphs[1].style.name == "List Bullet"  # bullet kept
        assert resume.read_docx(base).count("Managed a support team") == 1  # original untouched

        with Database(tmp / "t.db") as d:
            assert d.jobs.get(jid)["resume_path"] == str(out)
        dl = client.get(f"/api/jobs/{jid}/tailored-resume")
        assert dl.status_code == 200 and dl.data[:2] == b"PK"
    finally:
        webapp.Database, autotailor.TAILORED_DIR = real


if __name__ == "__main__":
    main()
