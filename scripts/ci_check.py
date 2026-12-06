#!/usr/bin/env python3
"""Single-command CI check: runs static/contract lints and full unittest suite."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    lint_cmd = [sys.executable, str(PROJECT_ROOT / "tools" / "repo_lint.py")]
    if "--strict-docs" in sys.argv:
        lint_cmd.append("--strict-docs")

    print("==> [1/2] Running repo_lint.py ...")
    r1 = subprocess.run(lint_cmd, cwd=str(PROJECT_ROOT))
    if r1.returncode != 0:
        return r1.returncode

    print("\n==> [2/2] Running unittest suite ...")
    test_cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    r2 = subprocess.run(test_cmd, cwd=str(PROJECT_ROOT))
    return r2.returncode


if __name__ == "__main__":
    raise SystemExit(main())
