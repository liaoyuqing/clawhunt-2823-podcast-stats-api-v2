"""Seed the fixture data and call the three endpoints end to end.

Usage (with PODCAST_DATABASE_URL and PODCAST_DB_SCHEMA exported):
    python scripts/demo_requests.py

Prints the JSON bodies used as evidence in docs/checks/api-samples.log.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

# Demo tool: bare identity headers are enough here. This is a local fixture
# downgrade, not the production default (production verifies gateway signatures).
os.environ.setdefault("PODCAST_AUTH_MODE", "dev")

from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from tests.fixtures_data import COL_A, E1, MARCH_FROM, MARCH_TO, ORG_A, USER_A, seed  # noqa: E402

SCHEMA = os.environ.get("PODCAST_DB_SCHEMA", "podcast_stats")

HEADERS = {
    "X-Org-Id": str(ORG_A),
    "X-User-Id": str(USER_A),
    "X-User-Role": "podcast_viewer",
}


def _truncate(engine) -> None:
    tables = ", ".join(f'"{table.name}"' for table in reversed(Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def main() -> int:
    url = os.environ.get("PODCAST_DATABASE_URL", "").strip()
    if not url:
        print("PODCAST_DATABASE_URL is not set", file=sys.stderr)
        return 2
    engine = create_engine(
        url,
        future=True,
        connect_args={"options": f"-csearch_path={SCHEMA}"},
    )
    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    command.upgrade(cfg, "head")

    _truncate(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        seed(session)
        session.commit()

    base = {"from": str(MARCH_FROM), "to": str(MARCH_TO)}
    with TestClient(app) as client:
        overview = client.get(
            "/api/admin/podcast/stats/overview",
            params={**base, "column": "founder-talk"},
            headers=HEADERS,
        )
        ranking = client.get(
            "/api/admin/podcast/stats/episodes",
            params={**base, "column": "founder-talk", "sort": "plays"},
            headers=HEADERS,
        )
        detail = client.get(
            f"/api/admin/podcast/stats/episodes/{E1}",
            params={"start": str(MARCH_FROM), "end": str(MARCH_TO)},
            headers=HEADERS,
        )
        too_long = client.get(
            "/api/admin/podcast/stats/overview",
            params={"from": "2025-03-30", "to": "2026-03-31"},
            headers=HEADERS,
        )
        forbidden = client.get(
            "/api/admin/podcast/stats/overview",
            params=base,
            headers={**HEADERS, "X-User-Role": "member"},
        )

    print("== GET /overview (column=founder-talk, 2026-03-01..2026-03-31) ==")
    print(json.dumps(overview.json(), ensure_ascii=False, indent=2, default=str))
    print("== GET /episodes?sort=plays ==")
    print(json.dumps(ranking.json(), ensure_ascii=False, indent=2, default=str))
    print("== GET /episodes/{id} ==")
    print(json.dumps(detail.json(), ensure_ascii=False, indent=2, default=str))
    print("== GET /overview, 367 day range ==")
    print(too_long.status_code, json.dumps(too_long.json(), ensure_ascii=False))
    print("== GET /overview, role=member ==")
    print(forbidden.status_code, json.dumps(forbidden.json(), ensure_ascii=False))
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())