"""Matching edge cases. Run: python tests/test_matcher.py

Guards the word-boundary behaviour — plain substring matching rejected
"International Solutions Engineer" because the exclude list contains "intern".

Runs against a self-contained fixture config so a fresh clone (and CI) can
run it with no setup. If you also have a real config.json, every case is
replayed against it as a second pass, so your live rules stay checked too.
"""

import json

from support import ROOT, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import matcher  # noqa: E402

# Deliberately minimal: exercises the matcher's LOGIC (word boundaries,
# exclude precedence, the two title tiers, negative boosts) rather than any
# one person's job search. Kept in-file so the suite has no data dependency.
FIXTURE = {
    "titles": {
        "include": ["sales engineer", "technical account manager",
                    "solutions consultant"],
        "include_needs_technical_signal": ["customer success manager", "account manager"],
        "exclude": ["intern", "engineering manager", "account executive"],
        "exclude_outside_match": ["manager"],
    },
    "keywords": {
        # Negative weight demotes without rejecting; that's what keeps
        # "Senior Solutions Consultant" alive at exactly the score floor.
        "boost": {"senior": -3, "pre-sales": 4},
        "technical_signal": ["api", "integration", "sdk"],
        "block": [],
    },
    "companies": {"exclude": []},
    "locations": {"united_states_only": True, "unknown_ok": True},
    "min_score": 10,
}

REAL_CONFIG_PATH = ROOT / "config.json"

# (title, description, should_be_rejected)
CASES = [
    ("International Sales Engineer", "", False),
    ("Internal Tools Sales Engineer", "", False),
    ("Solutions Engineer Intern", "", True),
    ("Technical Account Manager", "", False),
    ("Engineering Manager, Solutions", "", True),
    ("Sales Engineer", "", False),
    ("Senior Solutions Consultant", "", False),
    ("Pre-Sales Engineer", "", False),
    ("Account Executive, Enterprise", "", True),
    # exclude_outside_match: "manager" is intrinsic to the Technical Account
    # Manager target title, but disqualifying when bolted onto one.
    ("Senior Technical Account Manager", "", False),
    ("Technical Account Manager, Enterprise", "", False),
    ("Sales Engineer Enablement Manager", "", True),
    ("Manager, Solutions Consultant", "", True),
    ("Solutions Consultant", "", False),
    # "management" is a subject-matter word, not a people-management signal.
    # Excluding it rejected an insurance-vertical role, which is the opposite
    # of what this search wants — see _exclude_outside_match_notes.
    ("Sales Engineer - Insurance & Asset Management", "", False),
    ("Solutions Consultant, Vulnerability Management", "", False),
]

# Soft-tier behaviour (titles.include_needs_technical_signal): an ambiguous
# business title passes only when a technical signal also appears. Split out
# from CASES because the tier is optional — a config that leaves it empty is
# making a deliberate strategy choice, not regressing. Run against the fixture
# (which configures the tier) always; against a real config only if it uses it.
SOFT_TIER_CASES = [
    ("Customer Success Manager",
     "Owns the technical relationship, leads API integration and configuration reviews.",
     False),
    ("Customer Success Manager",
     "Builds relationships, drives renewals, and runs quarterly business reviews.",
     True),
    ("Account Manager", "Manages SDK integration and onboarding for enterprise accounts.", False),
    ("Account Manager", "Owns renewal and expansion revenue for a book of accounts.", True),
]


def run(config: dict, label: str, cases=None) -> int:
    print(f"--- {label} ---")
    failures = 0
    for title, description, should_reject in (cases if cases is not None else CASES):
        job = {"title": title, "description": description, "location": "Remote - US"}
        score, why = matcher.score(job, config)
        rejected = score < 0
        ok = rejected == should_reject
        failures += not ok
        mark = "ok  " if ok else "FAIL"
        print(f"{mark} {'REJECT' if rejected else f'score {score:>3}':<9} {title:<38} {why}")
    return failures


def run_home_state() -> int:
    """Remote jobs open only in some states are kept for people in them."""
    print("--- your state ---")
    config = {"titles": {"include": ["sales engineer"]},
              "locations": {"united_states_only": True, "local_cities": ["Columbus"], "home_state": "OH"}}
    cases = [("Remote - KY; Remote - OH", True), ("Remote, Ohio, United States, AMER", True),
             ("Remote U.S.", True), ("Columbus, OH", True), ("Remote - Minnesota, USA", False),
             ("Hybrid - Remote, OH", False), ("Denver, CO", False)]
    failures = 0
    for where, kept in cases:
        score, why = matcher.score({"title": "Sales Engineer", "description": "", "location": where}, config)
        ok = (score >= 0) == kept
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {'kept' if score >= 0 else 'dropped':<8} {where!r} {why}")
    config["locations"].pop("home_state")
    score, why = matcher.score({"title": "Sales Engineer", "description": "", "location": "Remote - Minnesota, USA"}, config)
    ok = score >= 0
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} no state set: a remote job in one state is kept {why}")
    return failures


def run_cases() -> int:
    failures = run_home_state()
    failures += run(FIXTURE, "fixture config")
    failures += run(FIXTURE, "fixture config — soft title tier", SOFT_TIER_CASES)

    # Second pass against the real config when one exists — catches a live
    # rule change that breaks an assumption these cases encode. Skipped on a
    # fresh clone and in CI, where config.json is git-ignored.
    if REAL_CONFIG_PATH.exists():
        real = json.loads(REAL_CONFIG_PATH.read_text(encoding="utf-8"))
        print()
        failures += run(real, "your config.json")
        if real.get("titles", {}).get("include_needs_technical_signal"):
            print()
            failures += run(real, "your config.json — soft title tier", SOFT_TIER_CASES)
        else:
            print("\n(your config.json has an empty soft title tier — "
                  "those 4 cases apply to the fixture only)")
    else:
        print("\n(no config.json — fixture pass only)")

    return failures


if __name__ == "__main__":
    main(run_cases())
