"""Shared bits for the test scripts: repo paths and a tiny check runner.

Each tests/test_*.py file is a plain script (no test framework needed):

    from support import check, main

    @check
    def something_works():
        assert ...

    if __name__ == "__main__":
        main()

`@check("readable name")` works too. Run one file with `python tests/test_x.py`
or everything with `python tests/run_all.py`.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT))  # so `import jobagent` works from any folder

CHECKS: list[tuple[str, object]] = []


def check(name_or_fn):
    """Register a check, as @check or @check("readable name")."""
    if callable(name_or_fn):
        CHECKS.append((name_or_fn.__name__, name_or_fn))
        return name_or_fn

    def register(fn):
        CHECKS.append((name_or_fn, fn))
        return fn
    return register


def run(checks=None) -> int:
    """Run the checks, print ok/FAIL per check, return the number that failed."""
    failures = 0
    for name, fn in CHECKS if checks is None else checks:
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {name}\n       {exc}")
        except Exception as exc:  # noqa: BLE001 - report, don't mask
            failures += 1
            print(f"ERROR {name}\n       {type(exc).__name__}: {exc}")
        else:
            print(f"ok   {name}")
    return failures


def main(failures: int | None = None) -> None:
    """Exit 0 if everything passed, 1 otherwise. Runs the registered checks
    unless the file already counted its own failures."""
    if failures is None:
        failures = run()
    print("\nall passed" if not failures else f"\n{failures} failed")
    raise SystemExit(1 if failures else 0)
