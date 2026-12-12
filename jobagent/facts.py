"""Quick facts from a job posting's text: experience asked for, degree,
travel, clearance, visa sponsorship, where you'd work and the kind of job.
Plain phrase matching; each fact keeps the sentence it came from so the user
can check it against the posting.
"""

from __future__ import annotations

import re

_SENTENCES = re.compile(r"(?<=[.!?;])\s+|\n+|•")


def _first(sentences: list[str], pattern: str):
    for s in sentences:
        m = re.search(pattern, s, re.I)
        if m:
            return m, s
    return None, None


def extract(description: str | None) -> list[dict]:
    """[{"label", "value", "quote"}, ...] in a fixed order; facts the posting
    doesn't mention are left out."""
    sentences = [re.sub(r"\s+", " ", s).strip() for s in _SENTENCES.split(description or "") if s.strip()]
    facts = []

    def add(label, value, quote):
        facts.append({"label": label, "value": value, "quote": quote[:240]})

    m, s = _first(sentences, r"\b(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*(\d{1,2})\s*)?\+?\s*years?\b(?:[^.]{0,60}?)\bexperience")
    if m:
        lo, hi = m.group(1), m.group(2)
        add("Experience", f"{lo}–{hi} years" if hi else f"{lo}+ years", s)

    m, s = _first(sentences, r"\b(ph\.?d|doctorate|master'?s|mba|bachelor'?s|associate'?s|b\.?s\.?|b\.?a\.?|degree)\b")
    if m:
        word = m.group(1).lower().replace(".", "")
        level = {"phd": "PhD", "doctorate": "PhD", "mba": "MBA", "masters": "Master's", "master's": "Master's",
                 "bs": "Bachelor's", "ba": "Bachelor's", "associates": "Associate's",
                 "associate's": "Associate's"}.get(word, "Bachelor's" if word.startswith("bachelor") else "Degree")
        equivalent = re.search(r"equivalent (?:work )?experience|or equivalent", s, re.I)
        preferred = re.search(r"\bprefer", s, re.I)
        add("Degree", level + (" or equivalent experience" if equivalent else "") + (" (preferred)" if preferred else ""), s)

    m, s = _first(sentences, r"(?:\b(\d{1,3})\s*%\s*(?:of (?:the )?time\s*)?(?:domestic |international )?travel|travel[^.]{0,30}?\b(\d{1,3})\s*%)")
    if m:
        add("Travel", f"Up to {m.group(1) or m.group(2)}%", s)
    else:
        m, s = _first(sentences, r"\b(no travel|travel (?:is )?(?:required|expected)|willing(?:ness)? to travel)\b")
        if m:
            add("Travel", "None" if m.group(1).lower() == "no travel" else "Some travel", s)

    m, s = _first(sentences, r"\b(top secret|ts/sci|secret clearance|security clearance|public trust)\b")
    if m:
        add("Clearance", m.group(1).upper() if m.group(1).lower() == "ts/sci" else m.group(1).capitalize(), s)

    m, s = _first(sentences, r"\b(?:not|unable to|cannot|can't|will not|won't|no|without)\b[^.]{0,40}?\bsponsor")
    if m:
        add("Visa sponsorship", "Not offered", s)
    else:
        m, s = _first(sentences, r"\b(?:will|can|able to) sponsor|\bsponsorship (?:is )?available")
        if m:
            add("Visa sponsorship", "Offered", s)

    m, s = _first(sentences, r"\b(\d)\s*(?:days?|x)\s*(?:per|a|/)\s*week\b[^.]{0,30}?\b(?:office|on-?site|in person)|\b(?:office|on-?site|in person)\b[^.]{0,30}?\b(\d)\s*(?:days?|x)\s*(?:per|a|/)\s*week")
    if m:
        add("Where", f"In office {m.group(1) or m.group(2)} days a week", s)
    else:
        for value, pattern in (("Remote", r"\b(?:fully|100%) remote\b|\bremote[- ]first\b"),
                               ("Hybrid", r"\bhybrid\b"),
                               ("On-site", r"\b(?:on-?site|in-office|in office)\b(?![- ]?(?:optional|flexib))")):
            m, s = _first(sentences, pattern)
            if m:
                add("Where", value, s)
                break

    m, s = _first(sentences, r"\b(contract[- ]to[- ]hire|temp[- ]to[- ]perm|full[- ]time|part[- ]time|contract(?:or)? (?:role|position)|temporary)\b")
    if m:
        add("Job type", m.group(1).replace("-", " ").capitalize(), s)
    return facts
