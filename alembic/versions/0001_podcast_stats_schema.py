"""podcast stats schema

Revision ID: 0001_podcast_stats
Revises:
Create Date: 2026-03-01
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_podcast_stats"
down_revision = None
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def _audit_columns() -> list[sa.Column]:
    return [
        sa.Column("org_id", UUID, nullable=False),
        sa.Column("site_id", UUID, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", UUID, nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "podcast_columns",
        sa.Column("id", UUID, primary_key=True),
        *_audit_columns(),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.UniqueConstraint("org_id", "slug", name="uq_podcast_columns_org_slug"),
    )

    op.create_table(
        "podcast_episodes",
        sa.Column("id", UUID, primary_key=True),
        *_audit_columns(),
        sa.Column(
            "column_id",
            UUID,
            sa.ForeignKey("podcast_columns.id", name="fk_podcast_episodes_column_id"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "production_stage",
            sa.String(length=32),
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_podcast_episodes_org_published",
        "podcast_episodes",
        ["org_id", "published_at"],
    )
    op.create_index(
        "ix_podcast_episodes_column", "podcast_episodes", ["column_id"]
    )

    op.create_table(
        "podcast_listen_daily",
        sa.Column("id", UUID, primary_key=True),
        *_audit_columns(),
        sa.Column(
            "episode_id",
            UUID,
            sa.ForeignKey("podcast_episodes.id", name="fk_podcast_listen_daily_episode_id"),
            nullable=False,
        ),
        sa.Column("stat_date", sa.Date(), nullable=False),
        sa.Column("plays", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "unique_listeners",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "listen_seconds",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "completed_plays",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "episode_id", "stat_date", name="uq_listen_daily_episode_date"
        ),
        sa.CheckConstraint("plays >= 0", name="plays_non_negative"),
        sa.CheckConstraint("unique_listeners >= 0", name="listeners_non_negative"),
    )
    op.create_index(
        "ix_podcast_listen_daily_date", "podcast_listen_daily", ["stat_date"]
    )

    op.create_table(
        "podcast_listen_source_daily",
        sa.Column("id", UUID, primary_key=True),
        *_audit_columns(),
        sa.Column(
            "episode_id",
            UUID,
            sa.ForeignKey(
                "podcast_episodes.id", name="fk_podcast_listen_source_daily_episode_id"
            ),
            nullable=False,
        ),
        sa.Column("stat_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("plays", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "unique_listeners",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "listen_seconds",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "episode_id",
            "stat_date",
            "source",
            name="uq_source_daily_episode_date_source",
        ),
    )

    op.create_table(
        "podcast_retention_buckets",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "episode_id",
            UUID,
            sa.ForeignKey("podcast_episodes.id", name="fk_retention_episode_id"),
            nullable=False,
        ),
        sa.Column("bucket_index", sa.Integer(), nullable=False),
        sa.Column(
            "listeners", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "episode_id", "bucket_index", name="uq_retention_episode_bucket"
        ),
        sa.CheckConstraint(
            "bucket_index >= 1 AND bucket_index <= 10", name="bucket_index_range"
        ),
    )

    op.create_table(
        "podcast_conversions",
        sa.Column("id", UUID, primary_key=True),
        *_audit_columns(),
        sa.Column(
            "episode_id",
            UUID,
            sa.ForeignKey("podcast_episodes.id", name="fk_conversions_episode_id"),
            nullable=False,
        ),
        sa.Column("conversion_type", sa.String(length=32), nullable=False),
        sa.Column("attribution", sa.String(length=16), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "attribution IN ('direct', 'assisted')", name="attribution_values"
        ),
    )
    op.create_index(
        "ix_podcast_conversions_episode", "podcast_conversions", ["episode_id"]
    )
    op.create_index(
        "ix_podcast_conversions_occurred", "podcast_conversions", ["occurred_at"]
    )

    op.create_table(
        "podcast_subscriptions",
        sa.Column("id", UUID, primary_key=True),
        *_audit_columns(),
        sa.Column(
            "column_id",
            UUID,
            sa.ForeignKey("podcast_columns.id", name="fk_subscriptions_column_id"),
            nullable=True,
        ),
        sa.Column(
            "episode_id",
            UUID,
            sa.ForeignKey("podcast_episodes.id", name="fk_subscriptions_episode_id"),
            nullable=True,
        ),
        sa.Column("member_ref", sa.String(length=64), nullable=False),
        sa.Column("subscribed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_podcast_subscriptions_subscribed",
        "podcast_subscriptions",
        ["subscribed_at"],
    )

    op.create_table(
        "podcast_workflow_logs",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("org_id", UUID, nullable=False),
        sa.Column("site_id", UUID, nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", UUID, nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("from_stage", sa.String(length=32), nullable=True),
        sa.Column("to_stage", sa.String(length=32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", UUID, nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_podcast_workflow_entity",
        "podcast_workflow_logs",
        ["entity_type", "entity_id", "action"],
    )


def downgrade() -> None:
    op.drop_index("ix_podcast_workflow_entity", table_name="podcast_workflow_logs")
    op.drop_table("podcast_workflow_logs")
    op.drop_index(
        "ix_podcast_subscriptions_subscribed", table_name="podcast_subscriptions"
    )
    op.drop_table("podcast_subscriptions")
    op.drop_index("ix_podcast_conversions_occurred", table_name="podcast_conversions")
    op.drop_index("ix_podcast_conversions_episode", table_name="podcast_conversions")
    op.drop_table("podcast_conversions")
    op.drop_table("podcast_retention_buckets")
    op.drop_table("podcast_listen_source_daily")
    op.drop_index("ix_podcast_listen_daily_date", table_name="podcast_listen_daily")
    op.drop_table("podcast_listen_daily")
    op.drop_index("ix_podcast_episodes_column", table_name="podcast_episodes")
    op.drop_index("ix_podcast_episodes_org_published", table_name="podcast_episodes")
    op.drop_table("podcast_episodes")
    op.drop_table("podcast_columns")
