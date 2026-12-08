"""Offline checks for the metric rules; no database, no network.

These tests import app.services.metrics only. They run in a plain virtualenv
with nothing but pytest and the standard library, which is what makes the
metric definitions independently reproducible.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.services.metrics import (
    change_pct,
    completion_rate,
    cycle_summary,
    day_span,
    fill_daily_series,
    previous_period,
    rank_episodes,
)


def test_completion_rate_is_weighted_ratio_of_sums():
    assert completion_rate(157, 330) == 47.58
    assert completion_rate(30, 60) == 50.0
    assert completion_rate(1, 3) == 33.33
    assert completion_rate(2, 3) == 66.67


def test_completion_rate_without_plays_is_zero():
    assert completion_rate(0, 0) == 0.0
    assert completion_rate(5, 0) == 0.0


def test_previous_period_is_adjacent_and_equally_long():
    assert previous_period(date(2026, 3, 1), 31) == (date(2026, 1, 29), date(2026, 2, 28))
    assert previous_period(date(2026, 3, 1), 1) == (date(2026, 2, 28), date(2026, 2, 28))
    assert previous_period(date(2024, 3, 1), 366) == (date(2023, 3, 1), date(2024, 2, 29))
    with pytest.raises(ValueError):
        previous_period(date(2026, 3, 1), 0)


def test_change_pct_matches_the_dashboard_rounding():
    assert change_pct(47.58, 50.0) == -4.84
    assert change_pct(330, 60) == 450.0
    assert change_pct(0, 0) is None
    assert change_pct(5, 0) is None


def test_daily_series_zero_fills_the_whole_range():
    start, end = date(2026, 3, 1), date(2026, 3, 3)
    series = fill_daily_series(
        start,
        end,
        {
            date(2026, 3, 2): {
                "plays": 200,
                "unique_listeners": 160,
                "listen_seconds": 60000,
                "completed_plays": 100,
                "new_subscriptions": 2,
                "intro_requests": 2,
            }
        },
    )
    assert [point["date"] for point in series] == [start, date(2026, 3, 2), end]
    assert series[0]["plays"] == 0 and series[0]["completion_rate"] == 0.0
    assert series[1]["completion_rate"] == 50.0
    assert series[1]["new_subscriptions"] == 2
    assert series[1]["intro_requests"] == 2
    assert day_span(start, end) == [start, date(2026, 3, 2), end]


def test_cycle_summary_median_max_and_missing():
    published = date(2026, 3, 10)
    summary = cycle_summary(
        [
            (published, 10),
            (published, 10),
            (published, 13),
            (published, 13),
            (published, None),
        ]
    )
    assert summary == {
        "median_days": 11.5,
        "max_days": 13,
        "samples": 4,
        "published_episodes": 5,
        "missing_stage_log": 1,
    }


def test_cycle_summary_excludes_negative_cycles_but_not_from_missing():
    summary = cycle_summary([(date(2026, 3, 1), -2), (date(2026, 3, 1), 5)])
    assert summary["median_days"] == 5
    assert summary["samples"] == 1
    assert summary["missing_stage_log"] == 0


def test_cycle_summary_without_samples_is_null():
    summary = cycle_summary([(date(2026, 3, 1), None)])
    assert summary["median_days"] is None
    assert summary["max_days"] is None
    assert summary["samples"] == 0
    assert summary["missing_stage_log"] == 1


def _row(episode_id: str, plays: int, rate: float, intro: int) -> dict:
    return {
        "episode_id": episode_id,
        "title": episode_id,
        "plays": plays,
        "completion_rate": rate,
        "intro_requests": intro,
    }


def test_rank_episodes_sorts_desc_with_stable_tie_break():
    rows = [
        _row("e1", 200, 50.0, 2),
        _row("e3", 40, 50.0, 1),
        _row("e2", 80, 43.75, 1),
        _row("e6", 10, 20.0, 0),
    ]
    by_plays = rank_episodes(rows, "plays", 1, 10)
    assert [row["episode_id"] for row in by_plays["items"]] == ["e1", "e2", "e3", "e6"]
    assert [row["rank"] for row in by_plays["items"]] == [1, 2, 3, 4]

    by_rate = rank_episodes(rows, "completion_rate", 1, 10)
    assert [row["episode_id"] for row in by_rate["items"]] == ["e1", "e3", "e2", "e6"]

    by_intro = rank_episodes(rows, "intro_requests", 1, 10)
    assert [row["episode_id"] for row in by_intro["items"]] == ["e1", "e2", "e3", "e6"]


def test_rank_episodes_pages_without_changing_total():
    rows = [_row(f"e{index}", 100 - index, 50.0, 0) for index in range(1, 6)]
    page_two = rank_episodes(rows, "plays", 2, 2)
    assert [row["episode_id"] for row in page_two["items"]] == ["e3", "e4"]
    assert [row["rank"] for row in page_two["items"]] == [3, 4]
    assert page_two["total"] == 5
    assert page_two["total_pages"] == 3


def test_rank_episodes_rejects_bad_input():
    with pytest.raises(ValueError):
        rank_episodes([], "listens", 1, 10)
    with pytest.raises(ValueError):
        rank_episodes([], "plays", 0, 10)
    with pytest.raises(ValueError):
        rank_episodes([], "plays", 1, 0)


def test_inclusive_range_length_examples():
    assert (date(2026, 3, 31) - date(2026, 3, 1)).days + 1 == 31
    assert (date(2024, 3, 1) - date(2023, 3, 1)).days == 366
    assert len(day_span(date(2024, 3, 1), date(2024, 3, 1))) == 1
