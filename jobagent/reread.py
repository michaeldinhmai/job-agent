"""Reread before applying: what's different about this posting.

Candidates who apply to many similar roles tend to send near-identical
applications and miss what a particular posting actually asks for. Before a
pre-fill starts, the dashboard shows the job description again and, if you've
already applied to a similar posting, the lines only this one has.
"""

from __future__ import annotations

import re

NEAR_DUPLICATE = 0.5   # share of words in common that counts as "similar"
MAX_SIMILAR = 3
MAX_LINES = 12

_WORD = re.compile(r"[a-z0-9][a-z0-9+#.-]*")


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall((text or "").lower()) if len(w) > 2}


def _lines(text: str) -> list[str]:
    """Sentences and bullet lines, long enough to mean something."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text or "")
    return [" ".join(p.strip(" \t•*-").split()) for p in parts if len(p.split()) >= 4]


def similarity(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def only_in(this: str, other: str) -> list[str]:
    """Lines of `this` posting that the other posting doesn't have."""
    seen = {line.lower() for line in _lines(other)}
    out = []
    for line in _lines(this):
        if line.lower() not in seen and line not in out:
            out.append(line)
    return out[:MAX_LINES]


def compare(job: dict, previous: list[dict]) -> list[dict]:
    """Postings you've applied to (or that are at the same company) that look
    like this one, most similar first, each with what only this one says."""
    found = []
    for p in previous:
        score = similarity(job["description"], p["description"])
        same_company = bool(job.get("company")) and \
            (job["company"] or "").strip().lower() == (p.get("company") or "").strip().lower()
        if score >= NEAR_DUPLICATE or same_company:
            found.append({"id": p["id"], "title": p["title"], "company": p["company"],
                          "status": p["status"], "applied_at": p.get("applied_at"),
                          "similarity": round(score, 2),
                          "only_here": only_in(job["description"], p["description"])})
    found.sort(key=lambda f: -f["similarity"])
    return found[:MAX_SIMILAR]


if __name__ == "__main__":
    a = "We need a support lead. You will run a team of 5. Experience with Zendesk is required."
    b = "We need a support lead. You will run a team of 5. Experience with Salesforce is required."
    assert 0.5 < similarity(a, b) < 1
    assert only_in(a, b) == ["Experience with Zendesk is required."], only_in(a, b)
    r = compare({"description": a, "company": "Acme"},
                [{"id": 1, "title": "t", "company": "Other", "status": "applied", "description": b}])
    assert r[0]["only_here"] == ["Experience with Zendesk is required."]
    print("ok")
