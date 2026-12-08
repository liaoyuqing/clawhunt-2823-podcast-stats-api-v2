#!/usr/bin/env python
"""Run the metric checks that need no database.

Usage:
    python scripts/offline_check.py

Exits 0 when every offline check passes. Nothing here reads
PODCAST_DATABASE_URL, so it works on a machine without PostgreSQL.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = [sys.executable, "-m", "pytest", "tests/test_logic_offline.py", "-q", "-p", "no:cacheprovider"]


def main() -> int:
    print("$ python -m pytest tests/test_logic_offline.py -q -p no:cacheprovider", flush=True)
    print("working directory: <repository root>", flush=True)
    completed = subprocess.run(COMMAND, cwd=ROOT)
    status = "PASSED" if completed.returncode == 0 else "FAILED"
    print(f"SUMMARY: offline metric checks {status}", flush=True)
    print(f"EXIT: {completed.returncode}", flush=True)
    return completed.returncode


if __name__ == "__main__":
    sys.exit(main())