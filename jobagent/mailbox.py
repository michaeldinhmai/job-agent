"""Read job-alert emails straight from the user's mailbox, so the alert sweep
works without Claude: Settings > Job-alert emails, the Check email button,
and the daily digest all use this.

It signs in over IMAP (the standard way email apps read mail) with an *app
password*: a separate code the user creates in their email account's
security settings, which they can revoke at any time. The password is kept
in the operating system's credential store; mail.json holds only the
address, server and options.

Only alert emails from known job sites are read. An email is moved to Trash
only after jobs were found in it and saved, so nothing is lost: Trash keeps
it for about 30 days.

If the user turns on "Look for replies from employers", recent emails whose
sender or subject names a company they applied to are read too (see
replies.py). Those are never moved or changed.
"""

from __future__ import annotations

import email
import email.policy
import imaplib
import json
import re
from datetime import date, timedelta

from . import alerts, replies
from .db import ROOT

SETTINGS_PATH = ROOT / "mail.json"  # git-ignored; never holds the password
KEYRING_SERVICE = "job-agent-mail"
SENDERS = ("jobalerts-noreply@linkedin.com", "jobs-noreply@linkedin.com",
           "jobs-listings@linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com")
MAX_EMAILS = 200  # per check; the rest wait for the next one

# Providers that still let email apps sign in with an app password.
PROVIDERS = {
    "gmail.com": ("imap.gmail.com", "https://myaccount.google.com/apppasswords"),
    "googlemail.com": ("imap.gmail.com", "https://myaccount.google.com/apppasswords"),
    "yahoo.com": ("imap.mail.yahoo.com", "https://login.yahoo.com/account/security/app-passwords"),
    "icloud.com": ("imap.mail.me.com", "https://account.apple.com"),
    "me.com": ("imap.mail.me.com", "https://account.apple.com"),
    "mac.com": ("imap.mail.me.com", "https://account.apple.com"),
    "aol.com": ("imap.aol.com", "https://login.aol.com/account/security/app-passwords"),
}
# Microsoft no longer lets email apps sign in to these with a password.
MICROSOFT = ("outlook.com", "hotmail.com", "live.com", "msn.com")

MESSAGES = {
    "bad_address": "Enter your full email address.",
    "microsoft": ("Outlook.com and Hotmail don't let apps sign in with a password any more. "
                  "Use Import alert email on the Jobs tab instead."),
    "need_server": ("job-agent doesn't know this email provider. Enter its IMAP server "
                    "(your provider's help pages list it, e.g. imap.example.com)."),
    "bad_server": "That doesn't look like a server name, e.g. imap.example.com.",
    "bad_password": "Paste the app password your email account gave you.",
    "login_failed": ("Your email provider refused the sign-in. Check the address, and use an "
                     "app password, not your normal password."),
    "unreachable": "Couldn't reach your email provider. Check your internet connection.",
    "not_set_up": "Connect your email in Settings first.",
    "no_keychain": "This computer has no secure place to keep the password.",
    "mailbox_error": "Your email provider returned an error. Try again later.",
}


class MailError(Exception):
    """A failure the user should hear about. `code` is a key of MESSAGES."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def message(code: str) -> str:
    return MESSAGES.get(code, MESSAGES["mailbox_error"])


# ---------- settings ----------

def provider(address: str) -> tuple[str | None, str | None]:
    """(IMAP server, where to create an app password) for an address."""
    domain = address.rsplit("@", 1)[-1].lower()
    return PROVIDERS.get(domain, (None, None))


_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")  # one part of a host name


def _is_host(name: str) -> bool:
    """A dotted host name like imap.example.com. Checked part by part, with no
    regex over the whole string, so long crafted input stays fast."""
    parts = name.split(".")
    return len(name) <= 253 and len(parts) >= 2 and all(_LABEL.fullmatch(p) for p in parts)


def _is_address(address: str) -> bool:
    if len(address) > 254 or address.count("@") != 1 or any(c.isspace() for c in address):
        return False
    local, domain = address.split("@")
    tld = domain.rsplit(".", 1)[-1]
    return bool(local) and "." in domain and len(tld) >= 2 and tld.isalpha() \
        and _is_host(domain.lower())


def validate(body: dict) -> dict:
    address = (body.get("address") or "").strip()
    if not _is_address(address):
        raise MailError("bad_address")
    if address.rsplit("@", 1)[1].lower() in MICROSOFT:
        raise MailError("microsoft")
    server = (body.get("server") or "").strip().lower() or provider(address)[0]
    if not server:
        raise MailError("need_server")
    if not _is_host(server):
        raise MailError("bad_server")
    password = "".join((body.get("password") or "").split())  # Google shows it in groups of 4
    if not 8 <= len(password) <= 200:
        raise MailError("bad_password")
    return {"address": address, "server": server, "password": password,
            "trash": body.get("trash") is not False, "replies": body.get("replies") is True}


def load() -> dict | None:
    """Saved settings with the password, or None if email isn't connected."""
    import keyring
    from keyring.errors import KeyringError

    if not SETTINGS_PATH.exists():
        return None
    data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    try:
        password = keyring.get_password(KEYRING_SERVICE, data.get("address", ""))
    except KeyringError:
        password = None
    return {**data, "password": password} if password else None


def public() -> dict:
    """What the browser may see: never the password."""
    s = load()
    if not s:
        return {"connected": False}
    return {"connected": True, "address": s["address"], "server": s["server"],
            "trash": s.get("trash", True), "replies": s.get("replies", False)}


def save(settings: dict, write_json) -> None:
    import keyring
    from keyring.errors import KeyringError

    try:
        keyring.set_password(KEYRING_SERVICE, settings["address"], settings["password"])
    except KeyringError:
        raise MailError("no_keychain") from None
    write_json(SETTINGS_PATH, {k: settings[k] for k in ("address", "server", "trash", "replies")})


def set_replies(on: bool, write_json) -> None:
    """Turn reading employer replies on or off for the connected mailbox."""
    if not SETTINGS_PATH.exists():
        raise MailError("not_set_up")
    data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    write_json(SETTINGS_PATH, {**data, "replies": bool(on)})


def forget() -> None:
    import keyring
    from keyring.errors import KeyringError

    if SETTINGS_PATH.exists():
        address = json.loads(SETTINGS_PATH.read_text(encoding="utf-8")).get("address", "")
        try:
            keyring.delete_password(KEYRING_SERVICE, address)
        except KeyringError:
            pass
        SETTINGS_PATH.unlink()


# ---------- reading mail ----------

def _connect(s: dict) -> imaplib.IMAP4_SSL:
    try:
        imap = imaplib.IMAP4_SSL(s["server"], timeout=30)
    except OSError:
        raise MailError("unreachable") from None
    try:
        imap.login(s["address"], s["password"])
    except imaplib.IMAP4.error:
        imap.logout()
        raise MailError("login_failed") from None
    return imap


def test(s: dict) -> None:
    """Sign in and open the inbox, or raise MailError."""
    imap = _connect(s)
    try:
        if imap.select("INBOX", readonly=True)[0] != "OK":
            raise MailError("mailbox_error")
    finally:
        imap.logout()


_LIST_LINE = re.compile(r'^\((?P<flags>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)$')


def _trash_folder(imap) -> str | None:
    """The mailbox flagged \\Trash, or a folder with a usual Trash name."""
    status, lines = imap.list()
    if status != "OK":
        return None
    names = {}
    for raw in lines:
        m = _LIST_LINE.match(raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))
        if not m:
            continue
        name = m.group("name").strip()
        if "\\trash" in m.group("flags").lower():
            return name
        names[name.strip('"').lower()] = name
    for usual in ("[gmail]/trash", "[google mail]/trash", "trash", "deleted messages", "deleted items"):
        if usual in names:
            return names[usual]
    return None


def _since(days: int) -> str:
    return (date.today() - timedelta(days=days)).strftime("%d-%b-%Y")


def _search_query(days: int) -> list[str]:
    """SINCE <date> plus OR-ed FROM terms, in IMAP's prefix form."""
    query = ["SINCE", _since(days)]
    for i, sender in enumerate(SENDERS):
        if i < len(SENDERS) - 1:
            query.append("OR")
        query += ["FROM", f'"{sender}"']
    return query


def _move_to_trash(imap, uid: bytes, trash: str) -> bool:
    if "MOVE" in imap.capabilities:
        return imap.uid("MOVE", uid, trash)[0] == "OK"
    if imap.uid("COPY", uid, trash)[0] != "OK":
        return False
    imap.uid("STORE", uid, "+FLAGS", "(\\Deleted)")
    imap.expunge()
    return True


def _fetch(imap, uid: bytes, part: str) -> bytes | None:
    status, parts = imap.uid("FETCH", uid, f"(BODY.PEEK[{part}])")
    return next((p[1] for p in parts if isinstance(p, tuple)), None) if status == "OK" else None


def _check_replies(imap, d, days: int) -> int:
    """Suggest status moves from recent replies by employers you're tracking.
    Reads each email's sender and subject; the body only of emails that name
    a tracked company. Returns how many new suggestions were saved."""
    jobs = d.jobs.by_statuses(tuple(replies.MOVES_FROM["rejected"]))
    if not jobs:
        return 0
    status, data = imap.uid("SEARCH", "SINCE", _since(days))
    if status != "OK":
        return 0
    added = 0
    for uid in (data[0] or b"").split()[-MAX_EMAILS:]:
        head = _fetch(imap, uid, "HEADER.FIELDS (FROM SUBJECT)")
        if head is None:
            continue
        msg = email.message_from_bytes(head, policy=email.policy.default)
        sender = str(msg["from"] or "").lower()
        if any(s in sender for s in SENDERS) or not replies.match_job(sender, str(msg["subject"] or ""), jobs):
            continue
        raw = _fetch(imap, uid, "")
        found = replies.read(raw, jobs) if raw else None
        if found and d.jobs.add_suggestion(found):
            added += 1
    d.commit()
    return added


def check(d, config: dict, days: int = 14) -> dict:
    """Import listings from recent alert emails. Emails with jobs in them go
    to Trash (if that option is on); the rest stay in the inbox."""
    s = load()
    if not s:
        raise MailError("not_set_up")
    from . import llm

    ai = llm.load_settings()
    ai = ai if ai and ai["read_emails"] else None
    imap = _connect(s)
    result = {"emails": 0, "imported": 0, "added": 0, "duplicates": 0, "trashed": 0,
              "unrecognised": [], "listings": [], "read_by_ai": 0, "ai_error": None, "updates": 0}
    try:
        if imap.select("INBOX")[0] != "OK":
            raise MailError("mailbox_error")
        status, data = imap.uid("SEARCH", *_search_query(days))
        if status != "OK":
            raise MailError("mailbox_error")
        uids = (data[0] or b"").split()[-MAX_EMAILS:]
        trash = _trash_folder(imap) if s.get("trash", True) else None
        for uid in uids:
            status, parts = imap.uid("FETCH", uid, "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None) if status == "OK" else None
            if raw is None:
                continue
            result["emails"] += 1
            try:
                jobs, by_ai = alerts.read_email(raw, ai)
            except llm.LLMError as e:  # e.g. out of credit: stop asking, keep reading
                result["ai_error"] = llm.message(e.code, ai["provider"])
                ai, jobs, by_ai = None, [], False
            r = alerts.add_listings(d, config, jobs)
            result["read_by_ai"] += by_ai and bool(r["found"])
            if not r["found"]:
                subject = email.message_from_bytes(raw, policy=email.policy.default)["subject"]
                result["unrecognised"].append(str(subject or "(no subject)")[:150])
                continue
            result["imported"] += 1
            result["added"] += r["added"]
            result["duplicates"] += r["duplicates"]
            result["listings"] += r["listings"]
            if trash and _move_to_trash(imap, uid, trash):
                result["trashed"] += 1
        if s.get("replies"):
            result["updates"] = _check_replies(imap, d, days)
    except imaplib.IMAP4.error:
        raise MailError("mailbox_error") from None
    finally:
        try:
            imap.logout()
        except (imaplib.IMAP4.error, OSError):
            pass
    return result
