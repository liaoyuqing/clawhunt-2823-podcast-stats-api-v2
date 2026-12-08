"""Sanity checks that the migration really ran on PostgreSQL 16."""
from __future__ import annotations

from sqlalchemy import Engine, text

from app.models import Base


def test_server_is_postgresql_16(engine: Engine) -> None:
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version()")).scalar_one()
    # Printed with -s so the evidence log records the real server build.
    print("SERVER_VERSION:", version)
    assert version.startswith("PostgreSQL 16"), version


def test_migration_created_every_table(engine: Engine) -> None:
    with engine.connect() as conn:
        installed = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema()"
                )
            )
        }
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    expected = {table.name for table in Base.metadata.sorted_tables}
    assert expected <= installed, expected - installed
    assert "alembic_version" in installed
    assert revision == "0001_podcast_stats"


def test_soft_delete_columns_exist(engine: Engine) -> None:
    with engine.connect() as conn:
        columns = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = 'podcast_episodes'"
                )
            )
        }
    assert {"id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at"} <= columns
