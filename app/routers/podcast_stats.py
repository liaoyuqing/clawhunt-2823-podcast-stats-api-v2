"""Read-only statistics endpoints used by the content dashboard."""
from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_session
from ..deps import Principal, get_principal
from ..schemas import (
    EpisodeDetailResponse,
    EpisodeRankingResponse,
    OverviewResponse,
)
from ..services import stats

router = APIRouter(prefix="/api/admin/podcast/stats", tags=["podcast-stats"])

ERROR_RESPONSES = {
    401: {"description": "Missing or unreadable caller identity"},
    403: {"description": "Caller role is below podcast_viewer"},
    404: {"description": "Episode not found in the caller data scope"},
    422: {"description": "Illegal range, sort, page or column parameter"},
}


@router.get("/overview", response_model=OverviewResponse, responses=ERROR_RESPONSES)
def overview(
    from_: date = Query(alias="from", description="inclusive start date (YYYY-MM-DD)"),
    to: date = Query(description="inclusive end date (YYYY-MM-DD)"),
    column: str | None = Query(
        default=None, description="column slug; omitted means every column of the org"
    ),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> dict:
    """Totals, per-day trend, previous-period comparison and production cycle."""
    return stats.overview(session, principal, from_, to, column)


@router.get("/episodes", response_model=EpisodeRankingResponse, responses=ERROR_RESPONSES)
def episodes(
    from_: date = Query(alias="from", description="inclusive start date (YYYY-MM-DD)"),
    to: date = Query(description="inclusive end date (YYYY-MM-DD)"),
    column: str | None = Query(default=None, description="column slug"),
    sort: str = Query(
        default="plays", description="plays | completion_rate | intro_requests"
    ),
    page: int = Query(default=1, description="1-based page number"),
    page_size: int = Query(default=stats.PAGE_SIZE_DEFAULT, description="rows per page"),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> dict:
    """Episode ranking for the selected range."""
    return stats.episode_ranking(
        session, principal, from_, to, column, sort, page, page_size
    )


@router.get(
    "/episodes/{episode_id}",
    response_model=EpisodeDetailResponse,
    responses=ERROR_RESPONSES,
)
def episode_detail(
    episode_id: UUID,
    start: date | None = Query(
        default=None,
        description=(
            "optional window start (YYYY-MM-DD), defaults to the episode "
            "publish date; only affects the per-day series length"
        ),
    ),
    end: date | None = Query(
        default=None,
        description=(
            "optional window end (YYYY-MM-DD), defaults to today (UTC); "
            "only affects the per-day series length"
        ),
    ),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> dict:
    """Per-day series, source distribution, 10 retention buckets, conversions.

    This endpoint takes no `from`/`to` parameters. It uses the optional
    `start`/`end` window for the series only; the source distribution is a
    response field, not a request parameter.
    """
    return stats.episode_detail(session, principal, episode_id, start, end)