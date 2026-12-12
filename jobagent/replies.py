"""Spot replies from employers you applied to, and suggest the status move
they imply: "we'd like to schedule an interview" -> interviewing, "we've
decided to move forward with other candidates" -> rejected, and so on.

Nothing changes on its own: each match becomes a suggestion the user accepts
or dismisses on the dashboard. Matching is by company name in the sender or
subject, and the reading is plain phrase matching on this computer; no email
is sent anywhere.
"""

from __future__ import annotations

import email
import email.policy
import re
from email.utils import parseaddr

from . import alerts

# Checked in this order: a rejection often thanks you for interviewing, and
# an invitation often thanks you for applying.
PATTERNS = (
    ("offer", (r"pleased to (?:extend|offer)\b", r"\boffer letter\b", r"\boffer of employment\b",
               r"extend (?:you )?(?:an|a formal|a written|this) offer")),
    ("rejected", (r"\b(?:not|won't|will not) (?:be )?(?:moving|move) forward with your",
                  r"\bdecided (?:not to|to not) (?:move|proceed|pursue|continue)",
                  r"\b(?:move|moving|proceed|go|going) forward with (?:other|another) (?:candidates?|applicants?)",
                  r"\bpursue other candidates", r"\b(?:position|role) has (?:now )?been filled",
                  r"\bno longer (?:being )?(?:under )?consider", r"\bregret to inform",
                  r"\bunable to (?:move forward|offer you)")),
    ("interviewing", (r"\b(?:schedule|set up|book) (?:a |an |your |some )?(?:time|call|interview|phone screen|chat|conversation|meeting)",
                      r"\binvite you to (?:an? )?(?:interview|call|chat|speak|meet)",
                      r"\binterview (?:invitation|invite|request)\b", r"\byour availability\b",
                      r"calendly\.com")),
    ("applied", (r"\bthank(?:s| you) for (?:applying|your application|submitting)",
                 r"\breceived your application\b", r"\bapplication (?:has been |was )?(?:received|submitted)\b")),
)
# "If selected, we'll reach out to schedule an interview" isn't an invitation.
_CONDITIONAL = re.compile(r"\b(?:if|should you|may|might|once|in the event)\b", re.I)
# Which current statuses each suggestion can move a job from.
MOVES_FROM = {
    "applied": ("shortlist",),
    "interviewing": ("shortlist", "applied"),
    "offer": ("shortlist", "applied", "interviewing"),
    "rejected": ("shortlist", "applied", "interviewing", "offer"),
}
_SUFFIX = re.compile(r"\b(?:inc|llc|ltd|corp|corporation|co|company|plc|gmbh|limited)\b")


def classify(subject: str, body: str) -> tuple[str, str] | None:
    """(status, the sentence that says so), or None."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", f"{subject}.\n{body}") if s.strip()]
    for status, patterns in PATTERNS:
        for s in sentences:
            if status in ("interviewing", "offer") and _CONDITIONAL.search(s):
                continue
            if any(re.search(p, s, re.I) for p in patterns):
                return status, re.sub(r"\s+", " ", s)[:240]
    return None


def _norm(text: str) -> str:
    return " ".join(_SUFFIX.sub(" ", re.sub(r"[^a-z0-9]+", " ", (text or "").lower())).split())


def match_job(sender: str, subject: str, jobs: list) -> dict | None:
    """The job this email is about: its company named in the sender's name,
    the sender's domain, or the subject. Several jobs at that company: the one
    whose title is in the subject, else the most recent application."""
    name, address = parseaddr(sender)
    domain = address.rsplit("@", 1)[-1].lower()
    labels = set(domain.split("."))
    text = f" {_norm(name)} {_norm(subject)} "
    found = []
    for j in jobs:
        company = _norm(j["company"])
        if len(company) < 3:
            continue
        if f" {company} " in text or company.replace(" ", "") in labels:
            found.append(j)
    if not found:
        return None
    titled = [j for j in found if _norm(j["title"]) and f" {_norm(j['title'])} " in text]
    return max(titled or found, key=lambda j: j["applied_at"] or "")


def read(raw: bytes, jobs: list) -> dict | None:
    """A suggestion for one email, or None if it's not about a job you're tracking."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    sender, subject = str(msg["from"] or ""), str(msg["subject"] or "")
    job = match_job(sender, subject, jobs)
    if not job:
        return None
    text, _ = alerts.email_content(raw)
    found = classify(subject, text)
    if not found or job["status"] not in MOVES_FROM[found[0]]:
        return None
    return {"job_id": job["id"], "status": found[0], "evidence": found[1],
            "subject": subject[:200], "sender": parseaddr(sender)[0] or parseaddr(sender)[1],
            "message_id": str(msg["message-id"] or f"{sender}|{subject}|{msg['date']}")[:300]}
