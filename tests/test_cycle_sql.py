"""The SQL percentile aggregate must equal the pure-Python oracle."""
from __future__ import annotations

from datetime import date

from app.services import stats
from app.services.metrics import cycle_summary
from tests.fixtures_data import COL_A, MARCH_FROM, MARCH_TO, ORG_A


def test_sql_percentile_cont_matches_python_oracle(db_session):
    sql_result = stats._cycle_stats(
        db_session, ORG_A, COL_A, MARCH_FROM, MARCH_TO
    )
    rows = [
        (date(2026, 3, 2), 10),   # E1: first editing 02-20
        (date(2026, 3, 5), 13),   # E2: soft-deleted 02-10 log ignored
        (date(2026, 3, 8), 10),   # E3: recording-only log does not count
        (date(2026, 3, 12), 13),  # E4
        (date(2026, 3, 25), None),  # E6: no editing log
    ]
    oracle = cycle_summary(rows)
    assert sql_result == oracle
    assert sql_result == {
        "median_days": 11.5,
        "max_days": 13,
        "samples": 4,
        "published_episodes": 5,
        "missing_stage_log": 1,
    }