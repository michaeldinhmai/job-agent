"""Settings API tests (setup screen + Settings tab). Run: python test_settings.py

Runs against copies of the .example.json templates in a temp dir — it never
reads or writes the real config.json / profile.json.
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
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


@with_temp_settings
def first_run_starts_blank(tmp, client):
    s = client.get("/api/settings").get_json()
    assert s["configured"] is False
    values = {f"{f['file']}.{f['path']}": f["value"] for f in s["fields"]}
    assert "example" not in json.dumps(values), "example placeholders leaked into the form"
    assert values["profile.email"] == "" and values["profile.name.first"] == ""
    assert values["config.keywords.boost"] == {"senior": -3}, "real defaults should survive"
    assert not (tmp / "config.json").exists(), "GET must not write anything"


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
    assert any("Rescore" in w for w in warnings)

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


@with_temp_settings
def bad_input_is_rejected_and_nothing_written(tmp, client):
    for payload in (
        {"config": {"min_score": "ten"}},
        {"config": {"keywords.boost": {"api": 1.5}}},
        {"config": {"titles.include": "not a list"}},
        {"profile": {"questions.require_sponsorship": "Maybe"}},
        {"config": {"sources.workday": []}},  # not form-editable
        {"profile": {"../../etc": "x"}},
    ):
        r = client.put("/api/settings", json=payload)
        assert r.status_code == 400, (payload, r.get_json())
    assert not (tmp / "config.json").exists() and not (tmp / "profile.json").exists()


@with_temp_settings
def cross_origin_save_is_blocked(tmp, client):
    r = client.put("/api/settings", json={"profile": {"email": "x@y.z"}},
                   headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert not (tmp / "profile.json").exists()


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


CHECKS = [first_run_starts_blank, save_writes_fields_and_keeps_the_rest,
          bad_input_is_rejected_and_nothing_written, cross_origin_save_is_blocked,
          resume_upload_saves_docx_and_sets_the_path]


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
