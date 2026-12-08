"""Print the PostgreSQL server version behind PODCAST_DATABASE_URL.

Usage: python scripts/pg_version.py
"""
from __future__ import annotations

import os
import sys

import psycopg


def main() -> int:
    url = os.environ.get("PODCAST_DATABASE_URL", "").strip()
    if not url:
        print("PODCAST_DATABASE_URL is not set", file=sys.stderr)
        return 2
    scheme = "postgresql+psycopg"
    dsn = url.replace(scheme + "://", "postgresql://", 1)
    with psycopg.connect(dsn) as conn:
        row = conn.execute("SHOW server_version").fetchone()
        version = conn.execute("SELECT version()").fetchone()[0]
    print(f"server_version: {row[0]}")
    print(f"version(): {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())