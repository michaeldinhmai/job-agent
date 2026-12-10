"""AI summary / resume match tests. No network, no real key.
Run: python test_llm.py

Provider calls go through each SDK with a mock HTTP transport, so the request
shape and error mapping are checked without spending anything.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

import anthropic
import httpx2
import keyring
import keyring.backend
import keyring.errors
import openai

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jobagent import llm, webapp  # noqa: E402
from jobagent.db import Database  # noqa: E402

CHECKS = []
RESUME = ("Jane Doe\nManaged a team of 5 support agents across two shifts.\n"
          "Built weekly reporting in Excel for 40 client accounts.\n")
JD = "We need someone to lead a customer support team and report on metrics. " * 5
GOOD = {
    "summary": "Lead a support team.",
    "must_haves": ["team leadership"], "nice_to_haves": ["SQL"],
    "rewrites": [
        {"original": "Managed a team of 5 support agents across two shifts.",
         "suggested": "Led a 5-person customer support team across two shifts.", "why": "JD says lead"},
        {"original": "Built weekly reporting in Excel for 40 client accounts.",
         "suggested": "Reported weekly metrics for 40 accounts, cutting churn 30%.", "why": "metrics"},
        {"original": "Ran a Kubernetes platform for 200 engineers.",
         "suggested": "Ran Kubernetes.", "why": "invented"},
    ],
    "gaps": ["SQL"],
}
KEY = "sk-test-0123456789abcd"


def check(fn):
    CHECKS.append(fn)
    return fn


def mocked(sdk, handler):
    """Make sdk.Anthropic / sdk.OpenAI use a mock transport and never retry."""
    cls_name = "Anthropic" if sdk is anthropic else "OpenAI"
    real = getattr(sdk, cls_name)

    def factory(**kw):
        return real(http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
                    max_retries=0, **kw)
    return sdk, cls_name, real, factory


def with_sdk(sdk, handler, fn):
    mod, name, real, factory = mocked(sdk, handler)
    setattr(mod, name, factory)
    try:
        return fn()
    finally:
        setattr(mod, name, real)


def anthropic_reply(text, stop="end_turn"):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}], "stop_reason": stop,
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}


# ---------- grounding ----------

@check
def ground_drops_invented_lines_and_flags_new_numbers():
    out = llm.ground(GOOD, RESUME)
    assert out["dropped_rewrites"] == 1, out
    assert [r["new_numbers"] for r in out["rewrites"]] == [[], ["30%"]], out["rewrites"]


@check
def ground_ignores_whitespace_and_case_differences():
    r = {"original": "managed a team of 5   support agents", "suggested": "x", "why": "y"}
    assert llm.ground({"rewrites": [r]}, RESUME)["dropped_rewrites"] == 0


# ---------- settings ----------

@check
def validate_settings_rejects_bad_input_and_fills_default_model():
    for bad in ({}, {"provider": "gemini", "api_key": KEY}, {"provider": "openai", "api_key": "short"},
                {"provider": "openai", "api_key": "has space in it 12345"},
                {"provider": "openai", "api_key": KEY, "model": "../etc"}):
        try:
            llm.validate_settings(bad)
        except llm.LLMError:
            continue
        raise AssertionError(f"accepted {bad}")
    assert llm.validate_settings({"provider": "anthropic", "api_key": f" {KEY} "}) == {
        "provider": "anthropic", "api_key": KEY, "model": "claude-opus-5-5"}


@check
def every_error_code_has_a_message_and_none_leak_details():
    import re as _re
    src = (Path(__file__).parent / "jobagent" / "llm.py").read_text(encoding="utf-8")
    codes = set(_re.findall(r'raise LLMError\("([a-z_]+)"\)', src))
    assert codes and codes <= set(llm.MESSAGES), codes - set(llm.MESSAGES)
    assert llm.message("bad_key", "openai") == "OpenAI rejected the API key. Check it, or replace it."
    assert llm.message("nonsense") == "AI match failed. Try again later."


@check
def llm_json_is_git_ignored():
    text = (Path(__file__).parent / ".gitignore").read_text(encoding="utf-8")
    assert "\nllm.json\n" in text


# ---------- providers ----------

@check
def anthropic_call_sends_schema_and_fallback_and_parses():
    seen = {}

    def handler(req):
        seen["body"], seen["headers"] = json.loads(req.content), req.headers
        return httpx2.Response(200, json=anthropic_reply(json.dumps(GOOD)))
    out = with_sdk(anthropic, handler, lambda: llm.match(
        "Support Lead", "Acme", JD, RESUME, {"provider": "anthropic", "api_key": KEY, "model": "claude-opus-5-5"}))
    body = seen["body"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default", body
    assert body["output_config"]["format"]["schema"] == llm.SCHEMA
    assert "server-side-fallback-2026-07-01" in seen["headers"]["anthropic-beta"]
    assert KEY in (seen["headers"].get("x-api-key", "") + seen["headers"].get("authorization", ""))
    assert out["provider"] == "Claude" and len(out["rewrites"]) == 2


@check
def anthropic_refusal_and_bad_key_become_readable_errors():
    def refuse(req):
        return httpx2.Response(200, json=anthropic_reply("", stop="refusal"))

    def denied(req):
        return httpx2.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "x"}})
    for handler, code in ((refuse, "refused"), (denied, "bad_key")):
        try:
            with_sdk(anthropic, handler, lambda: llm.match(
                "t", "c", JD, RESUME, {"provider": "anthropic", "api_key": KEY, "model": "m"}))
        except llm.LLMError as e:
            assert e.code == code, e.code
        else:
            raise AssertionError("no error")


@check
def openai_call_uses_strict_schema_and_parses():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return httpx2.Response(200, json={
            "id": "resp_1", "object": "response", "created_at": 0, "model": "gpt-5.5",
            "status": "completed", "output": [{"type": "message", "id": "m1", "role": "assistant",
                                               "status": "completed", "content": [
                {"type": "output_text", "text": json.dumps(GOOD), "annotations": []}]}],
            "parallel_tool_calls": True, "tool_choice": "auto", "tools": []})
    out = with_sdk(openai, handler, lambda: llm.match(
        "t", "c", JD, RESUME, {"provider": "openai", "api_key": KEY, "model": "gpt-5.5"}))
    fmt = seen["body"]["text"]["format"]
    assert fmt["strict"] is True and fmt["schema"] == llm.SCHEMA, fmt
    assert out["provider"] == "OpenAI" and out["dropped_rewrites"] == 1


@check
def malformed_model_output_is_an_error_not_a_crash():
    def handler(req):
        return httpx2.Response(200, json=anthropic_reply('{"summary": "only this"}'))
    try:
        with_sdk(anthropic, handler, lambda: llm.match(
            "t", "c", JD, RESUME, {"provider": "anthropic", "api_key": KEY, "model": "m"}))
    except llm.LLMError as e:
        assert e.code == "incomplete"
    else:
        raise AssertionError("no error")


# ---------- dashboard endpoints ----------

class MemoryKeyring(keyring.backend.KeyringBackend):
    """Stands in for the OS credential store so tests never touch the real one."""
    priority = 1

    def __init__(self):
        super().__init__()
        self.store = {}

    def get_password(self, service, user):
        return self.store.get((service, user))

    def set_password(self, service, user, password):
        self.store[(service, user)] = password

    def delete_password(self, service, user):
        if self.store.pop((service, user), None) is None:
            raise keyring.errors.PasswordDeleteError(user)


def sandbox(fn):
    def run():
        real = webapp.Database, llm.KEY_PATH, webapp._resume_text, webapp.cli.load_config
        real_ring = keyring.get_keyring()
        saved_env = {v["env"]: os.environ.pop(v["env"], None) for v in llm.PROVIDERS.values()}
        keyring.set_keyring(MemoryKeyring())
        with tempfile.TemporaryDirectory() as tmp:
            webapp.Database = lambda *a, **k: Database(Path(tmp) / "t.db")
            llm.KEY_PATH = Path(tmp) / "llm.json"
            webapp._resume_text = lambda: (RESUME, None)
            webapp.cli.load_config = lambda *a, **k: {
                "titles": {"include": ["support"], "exclude": []}, "keywords": {"boost": {}, "block": []},
                "companies": {"exclude": []}, "locations": {"unknown_ok": True}, "min_score": 0}
            try:
                client = webapp.app.test_client()
                jid = client.post("/api/jobs", json={
                    "title": "Support Lead", "company": "Acme", "url": "https://x.test/1",
                    "location": "Remote", "description": JD}).get_json()["id"]
                fn(client, jid)
            finally:
                webapp.Database, llm.KEY_PATH, webapp._resume_text, webapp.cli.load_config = real
                keyring.set_keyring(real_ring)
                for k, v in saved_env.items():
                    if v is not None:
                        os.environ[k] = v
    run.__name__ = fn.__name__
    return run


@check
@sandbox
def key_is_saved_masked_and_forgotten(client, jid):
    assert client.get("/api/llm").get_json()["configured"] is False
    r = client.put("/api/llm", json={"provider": "openai", "api_key": KEY})
    assert r.status_code == 200 and KEY not in r.get_data(as_text=True), r.get_data(as_text=True)
    s = client.get("/api/llm").get_json()
    assert s["key_hint"] == "…abcd" and s["model"] == "gpt-5.5" and KEY not in json.dumps(s)
    assert client.put("/api/llm", json={"provider": "x", "api_key": KEY}).status_code == 400
    assert client.delete("/api/llm").get_json()["configured"] is False
    assert not llm.KEY_PATH.exists()


@check
@sandbox
def key_lives_in_credential_store_not_in_llm_json(client, jid):
    client.put("/api/llm", json={"provider": "openai", "api_key": KEY})
    assert KEY not in llm.KEY_PATH.read_text(encoding="utf-8")
    assert keyring.get_password(llm.KEYRING_SERVICE, "openai") == KEY
    client.delete("/api/llm")
    assert keyring.get_password(llm.KEYRING_SERVICE, "openai") is None


@check
@sandbox
def environment_variable_works_without_saving(client, jid):
    os.environ["ANTHROPIC_API_KEY"] = KEY
    try:
        s = client.get("/api/llm").get_json()
        assert s["configured"] and s["provider"] == "anthropic", s
    finally:
        del os.environ["ANTHROPIC_API_KEY"]


@check
@sandbox
def no_credential_store_gives_a_clear_message(client, jid):
    from keyring.backends import fail
    keyring.set_keyring(fail.Keyring())
    r = client.put("/api/llm", json={"provider": "openai", "api_key": KEY})
    assert r.status_code == 400 and "environment variable" in r.get_json()["error"]
    assert not llm.KEY_PATH.exists()


@check
@sandbox
def match_without_key_asks_for_one_and_prompt_works_without_key(client, jid):
    r = client.post(f"/api/jobs/{jid}/ai-match")
    assert r.status_code == 400 and r.get_json()["needs_key"] is True
    p = client.get(f"/api/jobs/{jid}/ai-prompt").get_json()
    assert p["includes_resume"] and "Managed a team of 5" in p["prompt"] and "Must-haves" in p["prompt"]
    assert client.get("/api/jobs/9999/ai-prompt").status_code == 404


@check
@sandbox
def match_with_key_returns_grounded_result_and_maps_errors_to_502(client, jid):
    client.put("/api/llm", json={"provider": "anthropic", "api_key": KEY})
    ok = lambda req: httpx2.Response(200, json=anthropic_reply(json.dumps(GOOD)))  # noqa: E731
    data = with_sdk(anthropic, ok, lambda: client.post(f"/api/jobs/{jid}/ai-match").get_json())
    assert data["summary"] and data["dropped_rewrites"] == 1, data
    limited = lambda req: httpx2.Response(429, json={"type": "error", "error": {"type": "rate_limit_error", "message": "x"}})  # noqa: E731
    r = with_sdk(anthropic, limited, lambda: client.post(f"/api/jobs/{jid}/ai-match"))
    assert r.status_code == 502 and "rate limit" in r.get_json()["error"]


def main():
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
