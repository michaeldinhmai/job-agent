"""Run every test file, each in its own process (they patch module globals),
plus the JavaScript XSS check when node is installed.

    python tests/run_all.py          # everything
    python tests/run_all.py alerts   # only files whose name contains "alerts"
"""

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    wanted = sys.argv[1:]
    files = sorted(HERE.glob("test_*.py")) + sorted(HERE.glob("test_*.js"))
    files = [f for f in files if not wanted or any(w in f.name for w in wanted)]
    failed = []
    for f in files:
        if f.suffix == ".js":
            if not shutil.which("node"):
                print(f"skip {f.name} (node not installed)")
                continue
            cmd = ["node", str(f)]
        else:
            cmd = [sys.executable, str(f)]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            print(f"ok   {f.name}")
        else:
            failed.append(f.name)
            print(f"FAIL {f.name}\n{r.stdout}{r.stderr}")
    print(f"\n{len(files) - len(failed)} of {len(files)} files passed" +
          (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
