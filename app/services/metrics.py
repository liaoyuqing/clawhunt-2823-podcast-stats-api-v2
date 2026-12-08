"""Pure metric rules shared by the database service and the offline checks.

Everything in this module is standard library only: no SQLAlchemy, no database,
no environment variables. That is what makes the offline verification path
deterministic and independent of a live PostgreSQL instance (see
scripts/offline_check.py and tests/test_logic_offline.py).

Metric definitions (also in README.md):

* completion_rate   SUM(completed_plays) / SUM(plays), percent, 2 decimals
* previous_period   the equally long window immediately before the current one
* change_pct        (current - previous) / previous * 100, null when previous is 0
* fill_daily_series  every day in the inclusive range, zero filled
* cycle_summary     median / max / sample and missing counts of cycle_days
* rank_episodes     descending sort with an episode_id tie-break, then paging
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from statistics import median
from typing import Any


def completion_rate(completed: int, plays: int) -> float:
    """completed_plays / plays as a percentage with two decimals."""
    if plays <= 0:
        return 0.0
    return round(int(completed) * 100.0 / int(plays), 2)


def previous_period(date_from: date, days: int) -> tuple[date, date]:
    """Return the equally long window immediately before date_from."""
    if days < 1:
        raise ValueError("days must be positive")
    previous_to = date_from - timedelta(days=1)
    previous_from = previous_to - timedelta(days=days - 1)
    return previous_from, previous_to


def change_pct(current: float, previous: float) -> float | None:
    """Percent change, or None when the previous value is zero."""
    if not previous:
        return None
    return round((float(current) - float(previous)) / float(previous) * 100.0, 2)


def day_span(date_from: date, date_to: date) -> list[date]:
    """Inclusive list of days between two dates."""
    return [date_from + timedelta(days=offset) for offset in range((date_to - date_from).days + 1)]


def fill_daily_series(
    date_from: date,
    date_to: date,
    by_day: Mapping[date, Mapping[str, Any]],
) -> list[dict]:
    """Build one point per day, filling days without rows with zeros."""
    points: list[dict] = []
    for day in day_span(date_from, date_to):
        row = by_day.get(day, {})
        plays = int(row.get("plays", 0) or 0)
        points.append(
            {
                "date": day,
                "plays": plays,
                "unique_listeners": int(row.get("unique_listeners", 0) or 0),
                "listen_seconds": int(row.get("listen_seconds", 0) or 0),
                "completion_rate": completion_rate(int(row.get("completed_plays", 0) or 0), plays),
                "new_subscriptions": int(row.get("new_subscriptions", 0) or 0),
                "intro_requests": int(row.get("intro_requests", 0) or 0),
            }
        )
    return points


def cycle_summary(rows: Iterable[tuple[date, int | None]]) -> dict:
    """Summarise (published_date, cycle_days) pairs.

    ``cycle_days`` is None when the episode has no usable editing log. Negative
    cycles (log recorded after publication) are excluded from the median and the
    maximum but still count as "logged"; only None counts as missing.
    """
    published = list(rows)
    logged = [row[1] for row in published if row[1] is not None]
    cycles = [int(value) for value in logged if int(value) >= 0]
    return {
        "median_days": float(median(cycles)) if cycles else None,
        "max_days": max(cycles) if cycles else None,
        "samples": len(cycles),
        "published_episodes": len(published),
        "missing_stage_log": len(published) - len(logged),
    }


SORT_FIELDS = ("plays", "completion_rate", "intro_requests")


def rank_episodes(
    items: Sequence[Mapping[str, Any]],
    sort: str,
    page: int,
    page_size: int,
) -> dict:
    """Sort by ``sort`` descending, break ties by episode_id, then page.

    The caller passes already aggregated rows; this function is the single place
    that defines the ordering, so it can be verified without a database.
    """
    if sort not in SORT_FIELDS:
        raise ValueError(f"unsupported sort: {sort}")
    if page < 1:
        raise ValueError("page starts at 1")
    if page_size < 1:
        raise ValueError("page_size must be positive")

    def key(item: Mapping[str, Any]) -> tuple:
        return (-float(item[sort]), str(item["episode_id"]))

    ordered = sorted(items, key=key)
    offset = (page - 1) * page_size
    window = ordered[offset : offset + page_size]
    rows = []
    for index, item in enumerate(window):
        row = dict(item)
        row["rank"] = offset + index + 1
        rows.append(row)
    total = len(ordered)
    return {
        "items": rows,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }
