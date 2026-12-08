"""Response models (also drive the generated OpenAPI document)."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class RangeInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    date_from: date = Field(serialization_alias="from", validation_alias="from")
    date_to: date = Field(serialization_alias="to", validation_alias="to")
    days: int
    column: str | None = None


class Totals(BaseModel):
    plays: int
    unique_listeners: int
    listen_seconds: int
    completion_rate: float = Field(description="completed_plays / plays, percent, 2 decimals")
    new_subscriptions: int
    intro_requests: int


class PreviousPeriod(BaseModel):
    range: RangeInfo
    totals: Totals


class MetricDelta(BaseModel):
    current: float
    previous: float
    delta: float
    change_pct: float | None = Field(
        default=None,
        description="Percent change against the previous period; null when previous is zero",
    )


class TrendPoint(BaseModel):
    date: date
    plays: int
    unique_listeners: int
    listen_seconds: int
    completion_rate: float
    new_subscriptions: int
    intro_requests: int


class ProductionCycle(BaseModel):
    median_days: float | None
    max_days: int | None
    samples: int
    published_episodes: int
    missing_stage_log: int


class OverviewResponse(BaseModel):
    range: RangeInfo
    totals: Totals
    previous: PreviousPeriod
    comparison: dict[str, MetricDelta]
    trend: list[TrendPoint]
    production_cycle: ProductionCycle


class EpisodeRankRow(BaseModel):
    rank: int
    episode_id: uuid.UUID
    title: str
    published_at: datetime | None
    plays: int
    unique_listeners: int
    listen_seconds: int
    completion_rate: float
    intro_requests: int
    cycle_days: int | None


class EpisodeRankingResponse(BaseModel):
    range: RangeInfo
    sort: str
    page: int
    page_size: int
    total: int
    total_pages: int
    totals: Totals
    items: list[EpisodeRankRow]


class EpisodeInfo(BaseModel):
    episode_id: uuid.UUID
    title: str
    column: str | None
    published_at: datetime | None
    production_stage: str
    cycle_days: int | None


class SourceShare(BaseModel):
    source: str
    plays: int
    share_pct: float


class RetentionPoint(BaseModel):
    bucket: int
    listeners: int
    rate_pct: float


class Conversions(BaseModel):
    direct_intro_requests: int
    assisted_intro_requests: int
    total_intro_requests: int


class DetailRange(BaseModel):
    start: date
    end: date
    days: int
    column: str | None


class EpisodeDetailResponse(BaseModel):
    episode: EpisodeInfo
    range: DetailRange
    totals: Totals
    trend: list[TrendPoint]
    # Canonical source split: source name -> plays. Independent of start/end.
    source_distribution: dict[str, int]
    sources: list[SourceShare]
    retention: list[RetentionPoint]
    conversions: Conversions