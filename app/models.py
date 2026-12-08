"""ORM models for the podcast content dashboard.

All business tables carry the platform-wide audit columns:
id (UUID), org_id, site_id, created_at, created_by, updated_at, deleted_at.
Soft deleted rows are kept and filtered with deleted_at IS NULL.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class AuditMixin:
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class PodcastColumn(AuditMixin, Base):
    __tablename__ = "podcast_columns"

    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (
        UniqueConstraint("org_id", "slug", name="uq_podcast_columns_org_slug"),
    )


class Episode(AuditMixin, Base):
    __tablename__ = "podcast_episodes"

    id: Mapped[uuid.UUID] = uuid_pk()
    column_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("podcast_columns.id"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    production_stage: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'draft'")
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        Index("ix_podcast_episodes_org_published", "org_id", "published_at"),
        Index("ix_podcast_episodes_column", "column_id"),
    )


class ListenDaily(AuditMixin, Base):
    __tablename__ = "podcast_listen_daily"

    id: Mapped[uuid.UUID] = uuid_pk()
    episode_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("podcast_episodes.id"), nullable=False
    )
    stat_date: Mapped[date] = mapped_column(Date, nullable=False)
    plays: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    unique_listeners: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    listen_seconds: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    completed_plays: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )

    __table_args__ = (
        UniqueConstraint("episode_id", "stat_date", name="uq_listen_daily_episode_date"),
        CheckConstraint("plays >= 0", name="plays_non_negative"),
        CheckConstraint("unique_listeners >= 0", name="listeners_non_negative"),
        Index("ix_podcast_listen_daily_date", "stat_date"),
    )


class ListenSourceDaily(AuditMixin, Base):
    __tablename__ = "podcast_listen_source_daily"

    id: Mapped[uuid.UUID] = uuid_pk()
    episode_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("podcast_episodes.id"), nullable=False
    )
    stat_date: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    plays: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    unique_listeners: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    listen_seconds: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )

    __table_args__ = (
        UniqueConstraint(
            "episode_id", "stat_date", "source", name="uq_source_daily_episode_date_source"
        ),
    )


class RetentionBucket(Base):
    __tablename__ = "podcast_retention_buckets"

    id: Mapped[uuid.UUID] = uuid_pk()
    episode_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("podcast_episodes.id"), nullable=False
    )
    bucket_index: Mapped[int] = mapped_column(Integer, nullable=False)
    listeners: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("episode_id", "bucket_index", name="uq_retention_episode_bucket"),
        CheckConstraint(
            "bucket_index >= 1 AND bucket_index <= 10", name="bucket_index_range"
        ),
    )


class Conversion(AuditMixin, Base):
    __tablename__ = "podcast_conversions"

    id: Mapped[uuid.UUID] = uuid_pk()
    episode_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("podcast_episodes.id"), nullable=False
    )
    conversion_type: Mapped[str] = mapped_column(String(32), nullable=False)
    attribution: Mapped[str] = mapped_column(String(16), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "attribution IN ('direct', 'assisted')", name="attribution_values"
        ),
        Index("ix_podcast_conversions_episode", "episode_id"),
        Index("ix_podcast_conversions_occurred", "occurred_at"),
    )


class Subscription(AuditMixin, Base):
    __tablename__ = "podcast_subscriptions"

    id: Mapped[uuid.UUID] = uuid_pk()
    column_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("podcast_columns.id")
    )
    episode_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("podcast_episodes.id")
    )
    member_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    subscribed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (Index("ix_podcast_subscriptions_subscribed", "subscribed_at"),)


class WorkflowLog(Base):
    __tablename__ = "podcast_workflow_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    from_stage: Mapped[str | None] = mapped_column(String(32))
    to_stage: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_podcast_workflow_entity", "entity_type", "entity_id", "action"),
    )