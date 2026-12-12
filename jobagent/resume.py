"""Resume reading and job-description gap analysis.

What this does: tells you which terms a job description leans on, and which of
them your resume already demonstrates. That's a *reporting* tool — it shows you
where your real experience isn't being surfaced in the language the posting
uses.

What it deliberately does not do: invent experience, or stuff keywords you
can't back up. Both are easy to detect and end the conversation when a recruiter
spots them. Rewrite bullets to describe things you actually did, using the
posting's vocabulary where it genuinely applies.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

STOPWORDS = {
    "the", "and", "for", "with", "you", "your", "our", "will", "are", "that",
    "this", "have", "from", "their", "them", "they", "who", "has", "was",
    "not", "but", "all", "can", "may", "any", "out", "how", "its", "his",
    "her", "she", "him", "each", "more", "most", "other", "into", "than",
    "then", "these", "those", "such", "only", "own", "same", "too", "very",
    "just", "also", "about", "over", "under", "across", "within", "while",
    "work", "working", "team", "teams", "role", "job", "position", "company",
    "years", "year", "experience", "ability", "strong", "excellent", "good",
    "new", "help", "make", "take", "well", "use", "using", "used", "including",
    "etc", "per", "via", "must", "should", "would", "could", "able", "like",
    "one", "two", "three", "five", "plus", "least", "based", "high", "level",
    "we", "us", "is", "in", "to", "of", "on", "as", "at", "by", "or", "an",
    "a", "be", "it", "if", "so", "do", "does", "what", "when", "where",
    "which", "you'll", "we're", "you're", "join", "apply", "please", "email",
    "llc", "inc", "equal", "opportunity", "employer", "benefits",
    "salary", "range", "compensation", "eligible", "applicants", "candidate",
    "candidates", "requirements", "qualifications", "responsibilities",
    "preferred", "required", "bachelor", "master", "degree", "equivalent",
    # salary/EEO boilerplate that every posting carries
    "usd", "base", "bonus", "equity", "status", "veteran", "disability",
    "race", "religion", "gender", "orientation", "through", "background",
    "collaborate", "collaborating", "passion", "passionate", "diverse",
    "world", "career", "mission", "impact", "growth", "environment",
}

# Terms worth flagging even if they appear only once — the vocabulary of this
# job family, where a single mention still signals a real requirement.
# Packaged default: general workplace and widely used tools vocabulary that
# shows up across most professional job descriptions. Override with
# config.json's "resume_analysis.vocab" for the terms of your own field.
DEFAULT_VOCAB = {
    # working style / scope
    "stakeholder", "cross-functional", "customer-facing", "leadership",
    "mentoring", "budget", "roadmap", "strategy", "kpi", "okr", "reporting",
    "presentation", "negotiation", "project management", "agile", "scrum",
    "process improvement", "compliance", "vendor management", "forecasting",
    "onboarding", "training", "documentation",
    # common tools and platforms
    "excel", "sql", "python", "tableau", "power bi", "salesforce", "crm",
    "erp", "sap", "jira", "confluence", "hubspot", "google analytics",
    "figma", "adobe", "microsoft 365", "aws", "azure", "gcp", "cloud",
    "api", "saas", "security", "data analysis", "automation", "ai",
    "machine learning",
}

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#./-]*")


def read_docx(path: str | Path) -> str:
    """Extract all text from a .docx, including tables."""
    from docx import Document  # imported lazily so the rest of the CLI works without it

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(p for p in parts if p and p.strip())


def _tokens(text: str) -> list[str]:
    # TOKEN_RE keeps inner "." and "/" so "node.js" and "ci/cd" survive, but
    # that also glued sentence-ending periods on ("forecasting."), so a term
    # at the end of a sentence never matched the vocab or its other mentions.
    return [t for t in (m.rstrip("./-") for m in TOKEN_RE.findall(text.lower())) if t]


def _phrases(text: str) -> Counter:
    """Count 1-, 2-, and 3-grams, dropping anything stopword-anchored."""
    words = _tokens(text)
    counts: Counter = Counter()
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            gram = words[i : i + n]
            if gram[0] in STOPWORDS or gram[-1] in STOPWORDS:
                continue
            if any(len(w) < 2 for w in gram):
                continue
            # pure numbers are salary figures, not skills
            if all(w.replace(",", "").replace(".", "").isdigit() for w in gram):
                continue
            counts[" ".join(gram)] += 1
    return counts


def has_term(term: str, text: str) -> bool:
    pattern = r"\b" + re.escape(term).replace(r"\ ", r"[\s-]") + r"\b"
    return re.search(pattern, text, re.I) is not None


def analyze(resume_text: str, jd_text: str, top: int = 30,
            vocab: set[str] | None = None) -> dict:
    """Compare a resume against one job description.

    Returns terms the JD emphasises, split by whether the resume already
    evidences them. `vocab` overrides DEFAULT_VOCAB — pass
    config.get("resume_analysis", {}).get("vocab") to use a per-field list.
    """
    active_vocab = vocab if vocab is not None else DEFAULT_VOCAB
    counts = _phrases(jd_text)

    candidates: dict[str, int] = {}
    for term, n in counts.items():
        if n >= 2 or term in active_vocab:
            # Prefer the longer phrase when one contains another.
            candidates[term] = n * (2 if term in active_vocab else 1)

    ranked = sorted(candidates.items(), key=lambda kv: (-kv[1], kv[0]))
    matched, missing = [], []
    for term, weight in ranked:
        (matched if has_term(term, resume_text) else missing).append((term, weight))

    return {
        "matched": matched[:top],
        "missing": missing[:top],
        "coverage": len(matched) / max(len(ranked), 1),
        "jd_terms": len(ranked),
    }


# ---------- a tailored copy with lines you approved ----------

class RewriteError(ValueError):
    """A change that can't go on the resume; the message says why, for the user."""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def _numbers(s: str) -> set[str]:
    return set(re.findall(r"\d[\d,.]*%?", s or ""))


def _paragraphs(doc):
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def _set_text(paragraph, text: str) -> None:
    """Replace a paragraph's text, keeping its style and its first run's
    formatting (inline formatting inside the line is not kept)."""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(text)
        return
    runs[0].text = text
    for r in runs[1:]:
        r._element.getparent().remove(r._element)


def apply_rewrites(base: str | Path, out: str | Path, changes: list[dict]) -> int:
    """Copy the base resume to `out` with each change applied. A change is
    {"original": a line on the resume, "replacement": its new wording}.
    Only lines that are on the resume can change, and a replacement can't add
    a number the resume doesn't have. Raises RewriteError. Returns the count."""
    from docx import Document

    doc = Document(str(base))
    paragraphs = list(_paragraphs(doc))
    resume_numbers = _numbers("\n".join(p.text for p in paragraphs))
    for c in changes:
        original = " ".join(str(c.get("original", "")).split())
        replacement = " ".join(str(c.get("replacement", "")).split())
        if not original or not replacement:
            raise RewriteError("Each change needs the original line and its new wording.")
        if len(replacement) > 1000:
            raise RewriteError("A new line can be at most 1000 characters.")
        new_numbers = sorted(_numbers(replacement) - resume_numbers)
        if new_numbers:
            raise RewriteError(f"{', '.join(new_numbers)} isn't on your resume. Remove it, "
                               "or add it to your resume first if it's true.")
        target = _norm(original)
        for p in paragraphs:
            text = p.text
            if _norm(text) == target:
                _set_text(p, replacement)
                break
            squeezed = " ".join(text.split())
            if len(target) >= 8 and original in squeezed:  # a sentence within a longer line
                _set_text(p, squeezed.replace(original, replacement, 1))
                break
        else:
            raise RewriteError(f"Couldn't find this line on your resume: \"{original[:80]}\"")
    doc.save(str(out))
    return len(changes)
