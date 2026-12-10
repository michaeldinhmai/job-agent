"""AI job-description summary and resume match (optional, bring your own key).

Two ways in:
  * API key (Claude or OpenAI), stored in the git-ignored llm.json: the
    dashboard calls the provider and shows the result in place.
  * No key: build_prompt(..., for_chat=True) produces a prompt to paste into
    your own Claude or ChatGPT chat, which works with a plain subscription.

Same rule as the rest of job-agent: the model suggests, you decide. Results
are shown, never written to your resume. Suggested rewrites are kept only if
they rework a line that's really on your resume, and any number the model
introduces that isn't in your resume is flagged for you to check.
"""

from __future__ import annotations

import json
import os
import re

from .db import ROOT

# llm.json holds the chosen provider and model only. The API key itself goes
# in the operating system's credential store (Windows Credential Manager,
# macOS Keychain, the Linux Secret Service), never in a file. Where there's no
# credential store, the provider's usual environment variable works instead.
KEY_PATH = ROOT / "llm.json"
KEYRING_SERVICE = "job-agent"
PROVIDERS = {
    "anthropic": {"label": "Claude", "default_model": "claude-opus-5-5",
                  "key_url": "https://console.anthropic.com/settings/keys",
                  "env": "ANTHROPIC_API_KEY"},
    "openai": {"label": "OpenAI", "default_model": "gpt-5.5",
               "key_url": "https://platform.openai.com/api-keys",
               "env": "OPENAI_API_KEY"},
}
MAX_JD_CHARS = 30_000      # a JD longer than this is almost all boilerplate
MAX_RESUME_CHARS = 20_000

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "must_haves": {"type": "array", "items": {"type": "string"}},
        "nice_to_haves": {"type": "array", "items": {"type": "string"}},
        "rewrites": {"type": "array", "items": {
            "type": "object",
            "properties": {"original": {"type": "string"}, "suggested": {"type": "string"},
                           "why": {"type": "string"}},
            "required": ["original", "suggested", "why"],
            "additionalProperties": False,
        }},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "must_haves", "nice_to_haves", "rewrites", "gaps"],
    "additionalProperties": False,
}

_INSTRUCTIONS = """\
You are helping a job seeker decide whether to apply for a role and how to present \
their real experience for it.

1. Summarize the job in 3-4 plain sentences: what the person would actually do, \
for what kind of team, and at what level.
2. List the must-have requirements and the nice-to-haves, each as a short phrase.
3. Suggest up to 6 rewrites of lines from the resume so they use the posting's \
language where the experience genuinely matches. Each rewrite must start from one \
line copied exactly from the resume. Reword and reorder only: never add a tool, \
skill, employer, title, responsibility or number the resume doesn't already show. \
If a line has no honest connection to the job, leave it alone.
4. List the requirements the resume doesn't show evidence for. Present them as gaps \
to prepare for in an interview, not as text to add.
"""
_CHAT_FORMAT = """\
Answer with these headings: Summary, Must-haves, Nice-to-haves, Suggested rewrites \
(original line, then suggested line, then why), Gaps.
"""


# What the dashboard shows for each failure. The browser only ever gets one of
# these fixed sentences, picked by code, never exception text. {provider} is
# the provider's label ("Claude" or "OpenAI").
MESSAGES = {
    "no_key": "No API key set up.",
    "bad_key": "{provider} rejected the API key. Check it, or replace it.",
    "forbidden": "This API key isn't allowed to use that model.",
    "unknown_model": "{provider} doesn't recognise that model, or this key can't use it.",
    "rate_limit": "{provider}'s rate limit was hit, or the account is out of credit. Try again in a minute.",
    "unreachable": "Couldn't reach {provider}. Check your internet connection.",
    "server_error": "{provider} returned an error. Try again later.",
    "refused": "{provider} declined this request.",
    "cut_off": "The answer was cut off. Try again.",
    "bad_format": "The model's answer wasn't in the expected format. Try again.",
    "incomplete": "The model's answer was incomplete. Try again.",
    # Saving settings
    "bad_provider": "Choose Claude or OpenAI.",
    "bad_key_format": "Paste the whole API key (no spaces).",
    "bad_model": "The model must be a model id, like claude-opus-5-5 or gpt-5.5.",
    "no_keychain": ("This computer has no secure place to keep the key. Set the ANTHROPIC_API_KEY "
                    "or OPENAI_API_KEY environment variable instead, then restart job-agent."),
}


class LLMError(Exception):
    """A failure the user should hear about. `code` is a key of MESSAGES."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def message(code: str, provider: str | None = None) -> str:
    label = PROVIDERS.get(provider, {}).get("label", "The AI provider")
    return MESSAGES.get(code, "AI match failed. Try again later.").format(provider=label)


# ---------- key storage ----------

def _stored_key(provider: str) -> str | None:
    import keyring
    from keyring.errors import KeyringError

    try:
        key = keyring.get_password(KEYRING_SERVICE, provider)
    except KeyringError:
        key = None
    return key or os.environ.get(PROVIDERS[provider]["env"]) or None


def load_settings() -> dict | None:
    """Provider, model and key, or None if no key is set up."""
    data = json.loads(KEY_PATH.read_text(encoding="utf-8")) if KEY_PATH.exists() else {}
    provider = data.get("provider")
    if provider not in PROVIDERS:
        # Nothing saved: an environment variable alone is enough.
        provider = next((p for p, v in PROVIDERS.items() if os.environ.get(v["env"])), None)
        if not provider:
            return None
    key = _stored_key(provider)
    if not key:
        return None
    return {"provider": provider, "api_key": key,
            "model": data.get("model") or PROVIDERS[provider]["default_model"]}


def save_settings(settings: dict, write_json) -> None:
    """Key into the credential store, provider and model into llm.json.
    Raises LLMError("no_keychain") if there's no credential store."""
    import keyring
    from keyring.errors import KeyringError

    try:
        keyring.set_password(KEYRING_SERVICE, settings["provider"], settings["api_key"])
    except KeyringError:
        raise LLMError("no_keychain") from None
    write_json(KEY_PATH, {"provider": settings["provider"], "model": settings["model"]})


def forget_settings() -> None:
    import keyring
    from keyring.errors import KeyringError

    for provider in PROVIDERS:
        try:
            keyring.delete_password(KEYRING_SERVICE, provider)
        except KeyringError:  # not stored, or no credential store
            pass
    KEY_PATH.unlink(missing_ok=True)


def public_settings() -> dict:
    """What the browser may see: never the key itself, only its last 4 characters."""
    s = load_settings()
    base = {"providers": {k: {"label": v["label"], "default_model": v["default_model"],
                              "key_url": v["key_url"]} for k, v in PROVIDERS.items()}}
    if not s:
        return {**base, "configured": False}
    return {**base, "configured": True, "provider": s["provider"],
            "label": PROVIDERS[s["provider"]]["label"], "model": s["model"],
            "key_hint": "…" + s["api_key"][-4:]}


def validate_settings(body: dict) -> dict:
    provider = body.get("provider")
    if provider not in PROVIDERS:
        raise LLMError("bad_provider")
    key = body.get("api_key")
    if not isinstance(key, str) or not 10 <= len(key.strip()) <= 400 or any(c.isspace() for c in key.strip()):
        raise LLMError("bad_key_format")
    model = body.get("model") or PROVIDERS[provider]["default_model"]
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", model):
        raise LLMError("bad_model")
    return {"provider": provider, "api_key": key.strip(), "model": model}


# ---------- prompt ----------

def build_prompt(title: str, company: str, jd: str, resume_text: str | None,
                 for_chat: bool = False) -> str:
    resume_block = (resume_text or "").strip()[:MAX_RESUME_CHARS] or (
        "[Paste your resume text here before sending.]")
    return (_INSTRUCTIONS + (_CHAT_FORMAT if for_chat else "")
            + f"\n<job title=\"{title}\" company=\"{company or 'unknown'}\">\n"
            + jd.strip()[:MAX_JD_CHARS] + "\n</job>\n\n<resume>\n" + resume_block + "\n</resume>\n")


# ---------- grounding: keep the model honest ----------

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def _numbers(s: str) -> set[str]:
    return set(re.findall(r"\d[\d,.]*%?", s or ""))


def ground(result: dict, resume_text: str) -> dict:
    """Drop rewrites whose 'original' isn't really on the resume, and flag any
    number in a suggestion that appears nowhere on the resume."""
    resume_norm, resume_nums = _norm(resume_text), _numbers(resume_text)
    kept, dropped = [], 0
    for r in result.get("rewrites", []):
        original = _norm(r.get("original", ""))
        if len(original) < 8 or original not in resume_norm:
            dropped += 1
            continue
        new_numbers = sorted(_numbers(r.get("suggested", "")) - resume_nums)
        kept.append({**r, "new_numbers": new_numbers})
    return {**result, "rewrites": kept, "dropped_rewrites": dropped}


# ---------- provider calls ----------

def _call_anthropic(api_key: str, model: str, prompt: str) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    try:
        response = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            # On a safety decline, re-run on Anthropic's recommended fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium",
                           "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.AuthenticationError:
        raise LLMError("bad_key") from None
    except anthropic.PermissionDeniedError:
        raise LLMError("forbidden") from None
    except anthropic.NotFoundError:
        raise LLMError("unknown_model") from None
    except anthropic.RateLimitError:
        raise LLMError("rate_limit") from None
    except anthropic.APIConnectionError:
        raise LLMError("unreachable") from None
    except anthropic.APIStatusError:
        raise LLMError("server_error") from None
    if response.stop_reason == "refusal":
        raise LLMError("refused")
    if response.stop_reason == "max_tokens":
        raise LLMError("cut_off")
    return next(b.text for b in response.content if b.type == "text")


def _call_openai(api_key: str, model: str, prompt: str) -> str:
    import openai

    client = openai.OpenAI(api_key=api_key)
    try:
        response = client.responses.create(
            model=model,
            input=prompt,
            text={"format": {"type": "json_schema", "name": "jd_match",
                             "schema": SCHEMA, "strict": True}},
        )
    except openai.AuthenticationError:
        raise LLMError("bad_key") from None
    except openai.NotFoundError:
        raise LLMError("unknown_model") from None
    except openai.RateLimitError:
        raise LLMError("rate_limit") from None
    except openai.APIConnectionError:
        raise LLMError("unreachable") from None
    except openai.APIStatusError:
        raise LLMError("server_error") from None
    return response.output_text


_CALLERS = {"anthropic": _call_anthropic, "openai": _call_openai}


def match(title: str, company: str, jd: str, resume_text: str,
          settings: dict | None = None) -> dict:
    """Summarize the JD and suggest grounded resume rewrites. Raises LLMError."""
    settings = settings or load_settings()
    if not settings:
        raise LLMError("no_key")
    raw = _CALLERS[settings["provider"]](settings["api_key"], settings["model"],
                                         build_prompt(title, company, jd, resume_text))
    try:
        result = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise LLMError("bad_format") from None
    missing = [k for k in SCHEMA["required"] if k not in result]
    if missing:
        raise LLMError("incomplete")
    return {**ground(result, resume_text), "provider": PROVIDERS[settings["provider"]]["label"],
            "model": settings["model"]}
