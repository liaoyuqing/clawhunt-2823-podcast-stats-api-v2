"""Aggregation logic for the podcast content dashboard.

Metric definitions (also documented in README.md):

* plays              SUM(listen_daily.plays)
* unique_listeners   SUM(listen_daily.unique_listeners); the source table is a
                     daily roll-up, so listeners are de-duplicated per day and
                     summed across days, not globally de-duplicated
* listen_seconds     SUM(listen_daily.listen_seconds)
* completion_rate    SUM(completed_plays) / SUM(plays), weighted by plays,
                     expressed in percent with two decimals
* new_subscriptions  COUNT(subscriptions) by subscribed_at date
* intro_requests     COUNT(conversions) where conversion_type = 'intro_request'
* cycle_days         date(published_at) - date(first stage_change to 'editing')
                     for the episode, taken from the workflow log
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..config import MAX_RANGE_DAYS
from ..deps import Principal
from .metrics import (
    change_pct,
    completion_rate,
    fill_daily_series,
    previous_period,
    rank_episodes,
)
from ..models import (
    Conversion,
    Episode,
    ListenDaily,
    ListenSourceDaily,
    PodcastColumn,
    RetentionBucket,
    Subscription,
    WorkflowLog,
)

SORTS = ("plays", "completion_rate", "intro_requests")
PAGE_SIZE_DEFAULT = 20
PAGE_SIZE_MAX = 100


def _unprocessable(code: str, **extra: object) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": code, **extra})


def validate_range(date_from: date, date_to: date) -> int:
    """Return the inclusive day count, or raise 422 for an illegal range."""
    if date_from > date_to:
        raise _unprocessable(
            "invalid_range", message="from must not be later than to"
        )
    days = (date_to - date_from).days + 1
    if days > MAX_RANGE_DAYS:
        raise _unprocessable(
            "range_too_long",
            max_days=MAX_RANGE_DAYS,
            requested_days=days,
        )
    return days


def resolve_column(session: Session, org_id: UUID, slug: str | None) -> PodcastColumn | None:
    if slug is None or slug == "":
        return None
    column = session.scalar(
        select(PodcastColumn).where(
            PodcastColumn.org_id == org_id,
            PodcastColumn.slug == slug,
            PodcastColumn.deleted_at.is_(None),
        )
    )
    if column is None:
        raise _unprocessable("unknown_column", column=slug)
    return column


def _episode_conditions(org_id: UUID, column_id: UUID | None) -> list:
    conditions = [Episode.org_id == org_id, Episode.deleted_at.is_(None)]
    if column_id is not None:
        conditions.append(Episode.column_id == column_id)
    return conditions


def _listen_conditions(org_id: UUID, column_id: UUID | None, date_from: date, date_to: date) -> list:
    return [
        *_episode_conditions(org_id, column_id),
        ListenDaily.stat_date.between(date_from, date_to),
        ListenDaily.deleted_at.is_(None),
    ]


def _conversion_conditions(
    org_id: UUID, column_id: UUID | None, date_from: date, date_to: date
) -> list:
    return [
        *_episode_conditions(org_id, column_id),
        Conversion.deleted_at.is_(None),
        func.date(Conversion.occurred_at).between(date_from, date_to),
    ]


def _first_editing_subquery(org_id: UUID):
    return (
        select(func.min(WorkflowLog.created_at))
        .where(
            WorkflowLog.org_id == org_id,
            WorkflowLog.entity_type == "podcast_episode",
            WorkflowLog.entity_id == Episode.id,
            WorkflowLog.action == "stage_change",
            WorkflowLog.to_stage == "editing",
            WorkflowLog.deleted_at.is_(None),
        )
        .correlate(Episode)
        .scalar_subquery()
    )


def _cycle_expression(org_id: UUID):
    first_editing = _first_editing_subquery(org_id)
    return func.date(Episode.published_at) - func.date(first_editing)


def _rate(completed: int, plays: int) -> float:
    return completion_rate(completed, plays)


def _totals(
    session: Session,
    org_id: UUID,
    column_id: UUID | None,
    date_from: date,
    date_to: date,
    episode_id: UUID | None = None,
) -> dict:
    listen_stmt = (
        select(
            func.coalesce(func.sum(ListenDaily.plays), 0),
            func.coalesce(func.sum(ListenDaily.unique_listeners), 0),
            func.coalesce(func.sum(ListenDaily.listen_seconds), 0),
            func.coalesce(func.sum(ListenDaily.completed_plays), 0),
        )
        .select_from(ListenDaily)
        .join(Episode, Episode.id == ListenDaily.episode_id)
        .where(*_listen_conditions(org_id, column_id, date_from, date_to))
    )
    if episode_id is not None:
        listen_stmt = listen_stmt.where(ListenDaily.episode_id == episode_id)
    plays, listeners, seconds, completed = session.execute(listen_stmt).one()

    sub_stmt = (
        select(func.count())
        .select_from(Subscription)
        .where(
            Subscription.org_id == org_id,
            Subscription.deleted_at.is_(None),
            func.date(Subscription.subscribed_at).between(date_from, date_to),
        )
    )
    if episode_id is not None:
        sub_stmt = sub_stmt.where(Subscription.episode_id == episode_id)
    elif column_id is not None:
        sub_stmt = sub_stmt.where(Subscription.column_id == column_id)
    subscriptions = session.scalar(sub_stmt) or 0

    conv_stmt = (
        select(func.count())
        .select_from(Conversion)
        .join(Episode, Episode.id == Conversion.episode_id)
        .where(
            *_conversion_conditions(org_id, column_id, date_from, date_to),
            Conversion.conversion_type == "intro_request",
        )
    )
    if episode_id is not None:
        conv_stmt = conv_stmt.where(Conversion.episode_id == episode_id)
    intro_requests = session.scalar(conv_stmt) or 0

    return {
        "plays": int(plays),
        "unique_listeners": int(listeners),
        "listen_seconds": int(seconds),
        "completion_rate": _rate(int(completed), int(plays)),
        "new_subscriptions": int(subscriptions),
        "intro_requests": int(intro_requests),
    }


def _daily_series(
    session: Session,
    org_id: UUID,
    column_id: UUID | None,
    date_from: date,
    date_to: date,
    episode_id: UUID | None = None,
) -> list[dict]:
    listen_stmt = (
        select(
            ListenDaily.stat_date,
            func.sum(ListenDaily.plays),
            func.sum(ListenDaily.unique_listeners),
            func.sum(ListenDaily.listen_seconds),
            func.sum(ListenDaily.completed_plays),
        )
        .select_from(ListenDaily)
        .join(Episode, Episode.id == ListenDaily.episode_id)
        .where(*_listen_conditions(org_id, column_id, date_from, date_to))
        .group_by(ListenDaily.stat_date)
    )
    if episode_id is not None:
        listen_stmt = listen_stmt.where(ListenDaily.episode_id == episode_id)
    listen_map = {
        row[0]: row[1:] for row in session.execute(listen_stmt).all()
    }

    sub_stmt = (
        select(func.date(Subscription.subscribed_at), func.count())
        .select_from(Subscription)
        .where(
            Subscription.org_id == org_id,
            Subscription.deleted_at.is_(None),
            func.date(Subscription.subscribed_at).between(date_from, date_to),
        )
        .group_by(func.date(Subscription.subscribed_at))
    )
    if episode_id is not None:
        sub_stmt = sub_stmt.where(Subscription.episode_id == episode_id)
    elif column_id is not None:
        sub_stmt = sub_stmt.where(Subscription.column_id == column_id)
    sub_map = {row[0]: int(row[1]) for row in session.execute(sub_stmt).all()}

    conv_stmt = (
        select(func.date(Conversion.occurred_at), func.count())
        .select_from(Conversion)
        .join(Episode, Episode.id == Conversion.episode_id)
        .where(
            *_conversion_conditions(org_id, column_id, date_from, date_to),
            Conversion.conversion_type == "intro_request",
        )
        .group_by(func.date(Conversion.occurred_at))
    )
    if episode_id is not None:
        conv_stmt = conv_stmt.where(Conversion.episode_id == episode_id)
    conv_map = {row[0]: int(row[1]) for row in session.execute(conv_stmt).all()}

    by_day: dict[date, dict] = {}
    for day, values in listen_map.items():
        by_day.setdefault(day, {}).update(
            {
                "plays": values[0],
                "unique_listeners": values[1],
                "listen_seconds": values[2],
                "completed_plays": values[3],
            }
        )
    for day, count in sub_map.items():
        by_day.setdefault(day, {})["new_subscriptions"] = count
    for day, count in conv_map.items():
        by_day.setdefault(day, {})["intro_requests"] = count
    return fill_daily_series(date_from, date_to, by_day)


def _cycle_stats(
    session: Session, org_id: UUID, column_id: UUID | None, date_from: date, date_to: date
) -> dict:
    """Production-cycle summary computed by PostgreSQL, not by Python.

    One row per published episode carries `published_at::date - first_editing::date`.
    The median uses `percentile_cont(0.5) WITHIN GROUP`, the maximum uses `max()`
    and the sample count uses `count()`, all over the usable (non-negative)
    cycles. A second, cheap aggregate on the same subquery counts published
    episodes and episodes without an editing log.
    """
    cycle_expr = _cycle_expression(org_id)
    base_conditions = [
        *_episode_conditions(org_id, column_id),
        Episode.published_at.is_not(None),
        func.date(Episode.published_at).between(date_from, date_to),
    ]
    per_episode = select(cycle_expr.label("cycle_days")).where(*base_conditions).subquery()
    usable = (
        select(per_episode.c.cycle_days)
        .where(
            per_episode.c.cycle_days.is_not(None),
            per_episode.c.cycle_days >= 0,
        )
        .subquery()
    )
    median_days, max_days, samples = session.execute(
        select(
            func.percentile_cont(0.5).within_group(usable.c.cycle_days),
            func.max(usable.c.cycle_days),
            func.count(usable.c.cycle_days),
        )
    ).one()
    published_episodes, missing_stage_log = session.execute(
        select(
            func.count(),
            func.count().filter(per_episode.c.cycle_days.is_(None)),
        ).select_from(per_episode)
    ).one()
    return {
        "median_days": float(median_days) if median_days is not None else None,
        "max_days": int(max_days) if max_days is not None else None,
        "samples": int(samples or 0),
        "published_episodes": int(published_episodes or 0),
        "missing_stage_log": int(missing_stage_log or 0),
    }


def _metric_delta(current: float, previous: float, delta: float) -> dict:
    return {
        "current": current,
        "previous": previous,
        "delta": delta,
        "change_pct": change_pct(current, previous),
    }


def _comparison(current: dict, previous: dict) -> dict:
    comparison = {}
    for key in (
        "plays",
        "unique_listeners",
        "listen_seconds",
        "completion_rate",
        "new_subscriptions",
        "intro_requests",
    ):
        cur = current[key]
        prev = previous[key]
        comparison[key] = _metric_delta(float(cur), float(prev), round(float(cur) - float(prev), 2))
    return comparison


def overview(
    session: Session,
    principal: Principal,
    date_from: date,
    date_to: date,
    column_slug: str | None,
) -> dict:
    days = validate_range(date_from, date_to)
    column = resolve_column(session, principal.org_id, column_slug)
    column_id = column.id if column else None

    totals = _totals(session, principal.org_id, column_id, date_from, date_to)

    previous_from, previous_to = previous_period(date_from, days)
    previous_totals = _totals(
        session, principal.org_id, column_id, previous_from, previous_to
    )

    return {
        "range": {
            "from": date_from,
            "to": date_to,
            "days": days,
            "column": column.slug if column else None,
        },
        "totals": totals,
        "previous": {
            "range": {
                "from": previous_from,
                "to": previous_to,
                "days": days,
                "column": column.slug if column else None,
            },
            "totals": previous_totals,
        },
        "comparison": _comparison(totals, previous_totals),
        "trend": _daily_series(
            session, principal.org_id, column_id, date_from, date_to
        ),
        "production_cycle": _cycle_stats(
            session, principal.org_id, column_id, date_from, date_to
        ),
    }


def episode_ranking(
    session: Session,
    principal: Principal,
    date_from: date,
    date_to: date,
    column_slug: str | None,
    sort: str,
    page: int,
    page_size: int,
) -> dict:
    days = validate_range(date_from, date_to)
    if sort not in SORTS:
        raise _unprocessable("invalid_sort", allowed=list(SORTS))
    if page < 1:
        raise _unprocessable("invalid_page", message="page starts at 1")
    if page_size < 1 or page_size > PAGE_SIZE_MAX:
        raise _unprocessable("invalid_page_size", max_page_size=PAGE_SIZE_MAX)

    column = resolve_column(session, principal.org_id, column_slug)
    column_id = column.id if column else None

    listen_agg = (
        select(
            ListenDaily.episode_id.label("episode_id"),
            func.sum(ListenDaily.plays).label("plays"),
            func.sum(ListenDaily.unique_listeners).label("unique_listeners"),
            func.sum(ListenDaily.listen_seconds).label("listen_seconds"),
            func.sum(ListenDaily.completed_plays).label("completed_plays"),
        )
        .where(
            ListenDaily.stat_date.between(date_from, date_to),
            ListenDaily.deleted_at.is_(None),
        )
        .group_by(ListenDaily.episode_id)
        .subquery()
    )
    conversion_agg = (
        select(
            Conversion.episode_id.label("episode_id"),
            func.count().label("intro_requests"),
        )
        .where(
            Conversion.conversion_type == "intro_request",
            Conversion.deleted_at.is_(None),
            func.date(Conversion.occurred_at).between(date_from, date_to),
        )
        .group_by(Conversion.episode_id)
        .subquery()
    )

    plays_col = func.coalesce(listen_agg.c.plays, 0)
    completed_col = func.coalesce(listen_agg.c.completed_plays, 0)
    intro_col = func.coalesce(conversion_agg.c.intro_requests, 0)
    rate_col = case(
        (plays_col > 0, completed_col * 100.0 / plays_col),
        else_=0.0,
    )

    base = (
        select(
            Episode.id.label("episode_id"),
            Episode.title.label("title"),
            Episode.published_at.label("published_at"),
            plays_col.label("plays"),
            func.coalesce(listen_agg.c.unique_listeners, 0).label("unique_listeners"),
            func.coalesce(listen_agg.c.listen_seconds, 0).label("listen_seconds"),
            rate_col.label("completion_rate"),
            intro_col.label("intro_requests"),
            _cycle_expression(principal.org_id).label("cycle_days"),
        )
        .select_from(Episode)
        .outerjoin(listen_agg, listen_agg.c.episode_id == Episode.id)
        .outerjoin(conversion_agg, conversion_agg.c.episode_id == Episode.id)
        .where(
            *_episode_conditions(principal.org_id, column_id),
            Episode.published_at.is_not(None),
            plays_col > 0,
        )
    )

    rows = session.execute(base).all()
    aggregated = []
    for row in rows:
        cycle_days = row.cycle_days
        if cycle_days is not None:
            cycle_days = int(cycle_days)
        aggregated.append(
            {
                "episode_id": row.episode_id,
                "title": row.title,
                "published_at": row.published_at,
                "plays": int(row.plays),
                "unique_listeners": int(row.unique_listeners),
                "listen_seconds": int(row.listen_seconds),
                "completion_rate": round(float(row.completion_rate), 2),
                "intro_requests": int(row.intro_requests),
                "cycle_days": cycle_days,
            }
        )

    # Ordering and paging live in metrics.rank_episodes so the same rule can be
    # exercised offline, without a database.
    ranked = rank_episodes(aggregated, sort, page, page_size)
    items = ranked["items"]
    total = ranked["total"]
    total_pages = ranked["total_pages"]
    return {
        "range": {
            "from": date_from,
            "to": date_to,
            "days": days,
            "column": column.slug if column else None,
        },
        "sort": sort,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
        "totals": _totals(session, principal.org_id, column_id, date_from, date_to),
        "items": items,
    }


def _episode_or_404(session: Session, org_id: UUID, episode_id: UUID) -> Episode:
    episode = session.scalar(
        select(Episode).where(
            Episode.id == episode_id,
            Episode.org_id == org_id,
            Episode.deleted_at.is_(None),
        )
    )
    if episode is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "episode_not_found"},
        )
    return episode


def episode_detail(
    session: Session,
    principal: Principal,
    episode_id: UUID,
    start: date | None = None,
    end: date | None = None,
) -> dict:
    episode = _episode_or_404(session, principal.org_id, episode_id)
    today = datetime.now(timezone.utc).date()
    date_from = start or (
        episode.published_at.date() if episode.published_at is not None else today
    )
    date_to = end or today
    if date_from > date_to:
        raise _unprocessable(
            "invalid_window",
            message="start must not be later than end",
            start=date_from.isoformat(),
            end=date_to.isoformat(),
        )
    days = validate_range(date_from, date_to)

    column = session.get(PodcastColumn, episode.column_id)
    first_editing = session.scalar(
        select(func.min(WorkflowLog.created_at)).where(
            WorkflowLog.org_id == principal.org_id,
            WorkflowLog.entity_type == "podcast_episode",
            WorkflowLog.entity_id == episode.id,
            WorkflowLog.action == "stage_change",
            WorkflowLog.to_stage == "editing",
            WorkflowLog.deleted_at.is_(None),
        )
    )
    cycle_days = None
    if episode.published_at is not None and first_editing is not None:
        cycle_days = (
            episode.published_at.date() - first_editing.date()
        ).days

    totals = _totals(
        session,
        principal.org_id,
        episode.column_id,
        date_from,
        date_to,
        episode_id=episode.id,
    )

    source_rows = session.execute(
        select(ListenSourceDaily.source, func.sum(ListenSourceDaily.plays))
        .where(
            ListenSourceDaily.episode_id == episode.id,
            ListenSourceDaily.deleted_at.is_(None),
        )
        .group_by(ListenSourceDaily.source)
        .order_by(func.sum(ListenSourceDaily.plays).desc(), ListenSourceDaily.source.asc())
    ).all()
    source_total = sum(int(row[1]) for row in source_rows)
    sources = [
        {
            "source": row[0],
            "plays": int(row[1]),
            "share_pct": round(int(row[1]) * 100.0 / source_total, 2) if source_total else 0.0,
        }
        for row in source_rows
    ]

    bucket_rows = session.execute(
        select(RetentionBucket.bucket_index, RetentionBucket.listeners).where(
            RetentionBucket.episode_id == episode.id,
            RetentionBucket.deleted_at.is_(None),
        )
    ).all()
    bucket_map = {int(row[0]): int(row[1]) for row in bucket_rows}
    plays_total = totals["plays"]
    retention = [
        {
            "bucket": bucket,
            "listeners": bucket_map.get(bucket, 0),
            "rate_pct": round(bucket_map.get(bucket, 0) * 100.0 / plays_total, 2)
            if plays_total
            else 0.0,
        }
        for bucket in range(1, 11)
    ]

    conversion_rows = session.execute(
        select(Conversion.attribution, func.count())
        .where(
            Conversion.episode_id == episode.id,
            Conversion.conversion_type == "intro_request",
            Conversion.deleted_at.is_(None),
            func.date(Conversion.occurred_at).between(date_from, date_to),
        )
        .group_by(Conversion.attribution)
    ).all()
    by_attribution = {row[0]: int(row[1]) for row in conversion_rows}
    direct = by_attribution.get("direct", 0)
    assisted = by_attribution.get("assisted", 0)

    return {
        "episode": {
            "episode_id": episode.id,
            "title": episode.title,
            "column": column.slug if column else None,
            "published_at": episode.published_at,
            "production_stage": episode.production_stage,
            "cycle_days": cycle_days,
        },
        "range": {
            "start": date_from,
            "end": date_to,
            "days": days,
            "column": column.slug if column else None,
        },
        "totals": totals,
        "trend": _daily_series(
            session,
            principal.org_id,
            episode.column_id,
            date_from,
            date_to,
            episode_id=episode.id,
        ),
        "source_distribution": {row[0]: int(row[1]) for row in source_rows},
        "sources": sources,
        "retention": retention,
        "conversions": {
            "direct_intro_requests": direct,
            "assisted_intro_requests": assisted,
            "total_intro_requests": direct + assisted,
        },
    }