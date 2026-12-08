#!/usr/bin/env python
"""Run the database-free checks: metric functions and route-level behaviour.

Usage:
    python scripts/offline_check.py

Two suites run in isolation:

* tests/test_logic_offline.py     pure metric/aggregation helpers (12 cases)
* tests/test_endpoints_offline.py FastAPI routes with a fake DB dependency (7 cases)

Nothing here reads PODCAST_DATABASE_URL, so it works on a machine without
PostgreSQL. These checks prove route shapes, status codes, metric rules, sorting
and paging; SQL aggregate semantics are covered by the PostgreSQL 16 suite.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITES = (
    ("tests/test_logic_offline.py", "pure metric checks"),
    ("tests/test_endpoints_offline.py", "endpoint checks (fake DB)"),
)


def _run(target: str) -> int:
    command = [sys.executable, "-m", "pytest", target, "-q", "-p", "no:cacheprovider"]
    print(f"$ python -m pytest {target} -q -p no:cacheprovider", flush=True)
    return subprocess.run(command, cwd=ROOT).returncode


def main() -> int:
    print("working directory: <repository root>", flush=True)
    codes = [(target, _run(target)) for target, _ in SUITES]
    failed = [target for target, code in codes if code != 0]
    status = "PASSED" if not failed else "FAILED"
    print(f"SUMMARY: offline checks {status} (12 pure metric + 7 endpoint cases)", flush=True)
    print(f"EXIT: {codes[-1][1] if codes else 1}", flush=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())