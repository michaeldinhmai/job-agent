"""Rule-based scoring.

Deliberately dumb: substring matching on lowercased text. Run it, read the
output, and adjust config.json until the ranking looks like your judgement.
Only reach for an LLM pass once these rules stop being able to express what
you want.
"""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from . import locations as geo

TITLE_HIT = 10
LOCATION_HIT = 3

# Display-only normalization of the raw additive score to a 0-100 scale.
# It's a display convenience, not a new scoring model: the raw `score` field
# remains the one config.json's min_score and all comparisons operate on.
# Recalibrate whenever the live distribution shifts — e.g. after adding boost
# keywords — or the top of the range flattens into an indistinguishable band
# of 100/100.
#   2026-07-30: 20, from max observed 20, min_score 10 -> 50/100, p90 14 -> 70/100.
#   2026-08-12: 28, after role-priority boosts moved the ceiling. At 20, the top
#               25 of 75 matches all clamped to 100/100 — the entire top third
#               was unrankable on screen. Live now: max 28, p50 17, p95 23.
SCORE_SCALE_MAX = 28


def to_percent(score: int) -> int:
    """Map a raw additive score onto a 0-100 display scale, clamped both ends."""
    return max(0, min(100, round(score / SCORE_SCALE_MAX * 100)))

# A keyword in the title means the job *is* that thing. The same keyword in the
# description usually just means it appeared in a tech-stack list or a benefits
# blurb, so it earns a flat point and the total is capped — otherwise employers
# with long, keyword-dense postings crowd out everyone else.
# Boost weights may be NEGATIVE: a title hit subtracts, which demotes without
# rejecting (e.g. "senior": -3 ranks senior roles below mid-level ones).
DESCRIPTION_POINT = 1
DESCRIPTION_CAP = 4


@lru_cache(maxsize=1024)
def _pattern(term: str) -> re.Pattern:
    """Match on word boundaries, not raw substrings.

    Plain `in` checks misfire badly on these titles: "intern" would reject
    "International Solutions Engineer", and "poc" would hit inside unrelated
    words. Boundaries are only applied where the term actually ends in a word
    character, so "c++" and "pre-sales" still match.
    """
    prefix = r"\b" if term[:1].isalnum() else ""
    suffix = r"\b" if term[-1:].isalnum() else ""
    return re.compile(prefix + re.escape(term) + suffix)


def has(term: str, text: str) -> bool:
    term = term.lower().strip()
    return bool(term) and _pattern(term).search(text) is not None


def score(job: dict, config: dict) -> tuple[int, str]:
    """Return (score, human-readable reasons). Negative score means rejected."""
    titles = config.get("titles", {})
    keywords = config.get("keywords", {})
    locations = config.get("locations", {})
    companies = config.get("companies", {})

    company = (job.get("company") or "").lower()
    for term in companies.get("exclude", []):
        if has(term, company):
            return -1, f"excluded company: {term!r}"

    title = (job.get("title") or "").lower()
    description = (job.get("description") or "").lower()
    body = f"{title} {description}"

    for term in titles.get("exclude", []):
        if has(term, title):
            return -1, f"excluded title: {term!r}"
    for term in keywords.get("block", []):
        if has(term, body):
            return -1, f"blocked keyword: {term!r}"

    total = 0
    reasons: list[str] = []

    # Hard requirement, not a scoring nudge: with an include list configured,
    # a listing whose title matches none of them is rejected outright, even
    # if keyword boosts alone would otherwise clear min_score — the include
    # list exists to define the target roles, not just to nudge ranking
    # within them.
    include_titles = titles.get("include", [])
    matched = [t for t in include_titles if has(t, title)]

    # A second, looser tier for titles that are genuinely ambiguous across
    # companies — "Customer Success Manager"/"Account Manager"/"Renewal
    # Manager" can be the exact same job as a Technical Account Manager at
    # one company and pure relationship/renewals with zero technical scope
    # at another. Title text alone can't tell them apart, so these only pass
    # if the posting also shows a technical-signal keyword (in the title or
    # the description) — the title picks the track, the signal confirms it's
    # the technical flavor of that track.
    soft_titles = titles.get("include_needs_technical_signal", [])
    soft_matched = [t for t in soft_titles if has(t, title)] if not matched else []
    if soft_matched:
        technical_signal = keywords.get("technical_signal", [])
        signal_hit = next((k for k in technical_signal if has(k, body)), None)
        if not signal_hit:
            return -1, (f"title~{soft_matched[0]!r} but no technical signal "
                         f"in {technical_signal}")
        matched = soft_matched
        reasons.append(f"technical signal: {signal_hit!r}")

    if (include_titles or soft_titles) and not matched:
        return -1, f"title matches none of {include_titles + soft_titles}"

    # Words that are fine as part of a target title but disqualifying when
    # bolted onto one. "Manager" is the motivating case: "Technical Account
    # Manager" is an individual-contributor target role, while "Sales Engineer
    # Enablement Manager" and "Manager, Solutions Architect" are people
    # management. titles.exclude cannot express this — it is evaluated
    # unconditionally and before the include list, so listing "manager" there
    # rejects every TAM too. Here the matched target phrase is removed first
    # and the term is only disqualifying if it survives in the remainder.
    for term in titles.get("exclude_outside_match", []):
        if not has(term, title):
            continue
        remainder = title
        for phrase in matched:
            remainder = remainder.replace(phrase, " ")
        if has(term, remainder):
            return -1, f"excluded: {term!r} outside the matched title"

    if matched:
        total += TITLE_HIT
        reasons.append(f"title~{matched[0]!r} +{TITLE_HIT}")

    if locations.get("united_states_only"):
        where = geo.classify(job.get("location"))
        if where == "elsewhere":
            return -1, f"not US: {job.get('location')!r}"
        if where == "unknown" and not locations.get("unknown_ok", True):
            return -1, "location unknown"
        if where == "us":
            total += LOCATION_HIT
            reasons.append(f"US location +{LOCATION_HIT}")

    # Hard requirement, not a scoring nudge: reject anything that isn't
    # clearly remote-eligible AND isn't clearly based in one of your
    # allowed cities. Runs after the US check above, so a non-US "remote"
    # claim never gets here in the first place when united_states_only is on.
    local_cities = locations.get("local_cities") or []
    home_state = (locations.get("home_state") or "").upper() or None
    if local_cities or home_state:
        raw_location = job.get("location")
        city, state, country = geo.parse_us_location(raw_location)
        # Remote within named states ("Remote - OK; Remote - TX") is remote
        # for people in those states; "Remote U.S." is remote for everyone.
        remote_in = geo.remote_states(raw_location)
        # A posting that says "Hybrid" or "On-site" is not remote-eligible no
        # matter how its location parses: "Hybrid - US" yields no city and a US
        # country, which remote_label() would otherwise report as "Remote, US".
        is_remote = ((remote_in is not None or geo.remote_label(city, state, country) is not None)
                     and not geo.says_onsite(raw_location))
        is_local = bool(city) and city.lower() in {c.lower() for c in local_cities}
        if is_remote and remote_in and home_state and home_state not in remote_in and not is_local:
            return -1, f"remote only in {', '.join(sorted(remote_in))}, not {home_state}"
        if local_cities and not is_remote and not is_local:
            return -1, f"not remote and not in {local_cities}: {job.get('location')!r}"
        if is_local:
            reasons.append(f"local city: {city}")

    description_total = 0
    for word, weight in keywords.get("boost", {}).items():
        word, weight = word.lower(), int(weight)
        if has(word, title):
            total += weight
            reasons.append(f"{word}(title) {weight:+d}")
        elif weight > 0 and has(word, description) and description_total < DESCRIPTION_CAP:
            # Negative weights are title-only demotions; "senior" in a
            # description blurb shouldn't penalize a mid-level posting.
            description_total += DESCRIPTION_POINT
            reasons.append(f"{word}(desc) +{DESCRIPTION_POINT}")
    total += description_total

    return total, ", ".join(reasons) or "no signals"


def rescore_all(jobs, config: dict) -> int:
    """Re-run scoring over every stored row. Returns rows touched.

    `jobs` is a JobRepository (its `.conn` is used for the full-table scan;
    no `query()` filters apply here since this rescans everything)."""
    rows = jobs.conn.execute("SELECT * FROM jobs").fetchall()
    for row in rows:
        value, reasons = score(dict(row), config)
        jobs.set_score(row["id"], value, reasons)
    return len(rows)


# ---------- keyword suggestions from your own triage ----------

KEPT = frozenset({"shortlist", "applied", "interviewing", "offer"})
# "rejected" means the employer said no, which says nothing about whether the
# listing fit your search, so only "ignored" counts as negative feedback.
DISMISSED = frozenset({"ignored"})
SUGGEST_WEIGHT = 2
_STOPWORDS = frozenset(
    "a an and or of the for to in on at with by from as - & i ii iii iv us usa "
    "remote hybrid onsite full time part".split()
)


def _title_terms(title: str) -> set[str]:
    words = [w for w in re.findall(r"[a-z0-9+#]+", (title or "").lower())
             if w not in _STOPWORDS and len(w) > 1]
    return set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])}


def suggest_weights(rows, boost: dict, min_count: int = 3, limit: int = 15) -> list[dict]:
    """Suggest keyword-weight changes from how you've triaged listings.

    `rows` are (status, title) pairs. A title term that keeps showing up in
    listings you ignored but almost never in ones you kept gets a demotion
    suggestion, and the reverse gets a boost. Terms whose current weight
    already points the right way are skipped. Titles only: descriptions are
    mostly boilerplate shared by kept and ignored listings alike.
    ponytail: plain counts with a 4:1 ratio, not a statistical test; fine at
    the tens-to-hundreds of triaged listings one person produces."""
    kept, dismissed = Counter(), Counter()
    for status, title in rows:
        if status in KEPT:
            kept.update(_title_terms(title))
        elif status in DISMISSED:
            dismissed.update(_title_terms(title))
    current = {k.lower(): v for k, v in boost.items()}

    out = []
    for term in set(kept) | set(dismissed):
        k, d = kept[term], dismissed[term]
        weight = current.get(term)
        if d >= min_count and d >= 4 * k and (weight is None or weight > 0):
            out.append({"term": term, "suggested": -SUGGEST_WEIGHT, "current": weight,
                        "kept": k, "ignored": d})
        elif k >= min_count and k >= 4 * d and (weight is None or weight <= 0):
            out.append({"term": term, "suggested": SUGGEST_WEIGHT, "current": weight,
                        "kept": k, "ignored": d})
    # A two-word term with the same counts as one of its words adds nothing.
    counts = {s["term"]: (s["kept"], s["ignored"]) for s in out}
    out = [s for s in out if " " not in s["term"]
           or all(counts.get(w) != counts[s["term"]] for w in s["term"].split())]
    out.sort(key=lambda s: (-max(s["kept"], s["ignored"]), s["term"]))
    return out[:limit]
