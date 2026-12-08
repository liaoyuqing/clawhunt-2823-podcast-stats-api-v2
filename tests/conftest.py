"""Test wiring: a real PostgreSQL 16 database from PODCAST_DATABASE_URL.

The suite creates the target schema, applies the Alembic migration once per
session, truncates every table between tests and seeds the deterministic
fixture set from tests/fixtures_data.py.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]

# Fixture downgrade only: these tests exercise bare identity headers so they can
# run without a signing gateway. Production defaults to PODCAST_AUTH_MODE=
# production and refuses to start without PODCAST_GATEWAY_SECRET; see
# tests/test_auth.py for that behaviour.
os.environ.setdefault("PODCAST_AUTH_MODE", "dev")

DB_URL = os.environ.get("PODCAST_DATABASE_URL", "").strip()
SCHEMA = os.environ.get("PODCAST_DB_SCHEMA", "").strip() or "podcast_stats"

if DB_URL:
    os.environ["PODCAST_DATABASE_URL"] = DB_URL
    os.environ["PODCAST_DB_SCHEMA"] = SCHEMA

from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from tests.fixtures_data import (  # noqa: E402
    ORG_A,
    ORG_B,
    USER_A,
    seed,
)


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    if not DB_URL:
        pytest.fail(
            "PODCAST_DATABASE_URL must point at a PostgreSQL 16 test database",
            pytrace=False,
        )
    eng = create_engine(
        DB_URL,
        future=True,
        connect_args={"options": f"-csearch_path={SCHEMA}"},
    )
    with eng.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


def _truncate(engine: Engine) -> None:
    tables = ", ".join(f'"{table.name}"' for table in reversed(Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture()
def db_session(engine: Engine) -> Iterator[Session]:
    _truncate(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = factory()
    seed(session)
    session.commit()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session: Session) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def viewer_headers() -> dict[str, str]:
    return {
        "X-Org-Id": str(ORG_A),
        "X-User-Id": str(USER_A),
        "X-User-Role": "podcast_viewer",
    }


@pytest.fixture()
def other_org_headers() -> dict[str, str]:
    return {
        "X-Org-Id": str(ORG_B),
        "X-User-Id": "22222222-2222-4222-8222-444444444444",
        "X-User-Role": "podcast_viewer",
    }