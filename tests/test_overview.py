"""Acceptance criteria 1, 2 and 3: overview totals, range cap, cycle median."""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.fixtures_data import COL_A, E1, E2, EXPECTED, MARCH_FROM, MARCH_TO, ORG_A

URL = "/api/admin/podcast/stats/overview"


def _overview(client: TestClient, headers: dict[str, str], **params: object):
    query = {"from": str(MARCH_FROM), "to": str(MARCH_TO), "column": "founder-talk"}
    query.update({key: str(value) for key, value in params.items()})
    response = client.get(URL, params=query, headers=headers)
    return response, query


def test_overview_totals_match_independent_sql_sum(
    client: TestClient, viewer_headers: dict[str, str], engine: Engine
) -> None:
    response, query = _overview(client, viewer_headers)
    assert response.status_code == 200, response.text
    body = response.json()

    with engine.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT COALESCE(SUM(l.plays), 0),
                       COALESCE(SUM(l.unique_listeners), 0),
                       COALESCE(SUM(l.listen_seconds), 0),
                       COALESCE(SUM(l.completed_plays), 0)
                FROM podcast_listen_daily l
                JOIN podcast_episodes e ON e.id = l.episode_id
                WHERE e.org_id = :org
                  AND e.column_id = :col
                  AND e.deleted_at IS NULL
                  AND l.deleted_at IS NULL
                  AND l.stat_date BETWEEN :date_from AND :date_to
                """
            ),
            {
                "org": ORG_A,
                "col": COL_A,
                "date_from": MARCH_FROM,
                "date_to": MARCH_TO,
            },
        ).one()
    assert tuple(int(value) for value in row) == (330, 270, 88800, 157)

    totals = body["totals"]
    assert totals["plays"] == EXPECTED["march"]["plays"] == 330
    assert totals["unique_listeners"] == 270
    assert totals["listen_seconds"] == 88800
    assert totals["completion_rate"] == 47.58
    assert totals["new_subscriptions"] == 3
    assert totals["intro_requests"] == 4

    # The soft deleted listening row (9999 plays) and the soft deleted episode
    # (500 plays) must not leak into the answer.
    assert body["totals"]["plays"] != 330 + 9999 + 500
    assert body["range"] == {
        "from": "2026-03-01",
        "to": "2026-03-31",
        "days": 31,
        "column": "founder-talk",
    }
    assert query["from"] == "2026-03-01"


def test_overview_trend_series_is_zero_filled(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response, _ = _overview(client, viewer_headers)
    assert response.status_code == 200, response.text
    trend = response.json()["trend"]

    assert len(trend) == 31
    assert trend[0]["date"] == "2026-03-01"
    assert trend[-1]["date"] == "2026-03-31"

    assert [point["plays"] for point in trend[:4]] == [150, 120, 60, 0]
    assert [point["unique_listeners"] for point in trend[:4]] == [125, 95, 50, 0]
    assert [point["listen_seconds"] for point in trend[:4]] == [42000, 33000, 13800, 0]
    assert [point["completion_rate"] for point in trend[:4]] == [46.67, 50.0, 45.0, 0.0]
    assert [point["new_subscriptions"] for point in trend[:6]] == [0, 1, 1, 0, 1, 0]
    assert [point["intro_requests"] for point in trend[:4]] == [1, 1, 2, 0]
    assert all(point["plays"] == 0 for point in trend[3:])


def test_overview_previous_period_and_comparison(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response, _ = _overview(client, viewer_headers)
    body = response.json()

    assert body["previous"]["range"] == {
        "from": "2026-01-29",
        "to": "2026-02-28",
        "days": 31,
        "column": "founder-talk",
    }
    previous = body["previous"]["totals"]
    assert previous["plays"] == 60
    assert previous["unique_listeners"] == 45
    assert previous["listen_seconds"] == 18000
    assert previous["completion_rate"] == 50.0
    assert previous["new_subscriptions"] == 1
    assert previous["intro_requests"] == 1

    comparison = body["comparison"]
    assert comparison["plays"]["change_pct"] == 450.0
    assert comparison["plays"]["delta"] == 270.0
    assert comparison["unique_listeners"]["change_pct"] == 500.0
    assert comparison["listen_seconds"]["change_pct"] == 393.33
    # The API compares the rounded rates a dashboard displays:
    # (47.58 - 50.00) / 50.00 * 100 = -4.84 %
    assert comparison["completion_rate"]["change_pct"] == -4.84
    assert comparison["new_subscriptions"]["change_pct"] == 200.0
    assert comparison["intro_requests"]["change_pct"] == 300.0


def test_overview_completion_rate_is_play_weighted(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response, _ = _overview(client, viewer_headers)
    rate = response.json()["totals"]["completion_rate"]

    # Weighted: 157 / 330 = 47.5757...%
    assert rate == 47.58
    # An unweighted mean of the four per-episode rates (50.00, 43.75, 50.00,
    # 20.00) would be 40.94 and would understate the headline number.
    naive_mean = round((50.0 + 43.75 + 50.0 + 20.0) / 4, 2)
    assert naive_mean == 40.94
    assert rate != naive_mean


def test_overview_production_cycle_median_matches_hand_calculation(
    client: TestClient, viewer_headers: dict[str, str], engine: Engine
) -> None:
    response, _ = _overview(client, viewer_headers)
    cycle = response.json()["production_cycle"]

    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT e.id, e.published_at::date - MIN(w.created_at)::date AS cycle_days
                FROM podcast_episodes e
                JOIN podcast_workflow_logs w
                  ON w.entity_id = e.id
                 AND w.action = 'stage_change'
                 AND w.to_stage = 'editing'
                 AND w.deleted_at IS NULL
                WHERE e.org_id = :org
                  AND e.column_id = :col
                  AND e.deleted_at IS NULL
                  AND e.published_at::date BETWEEN :date_from AND :date_to
                GROUP BY e.id, e.published_at
                """
            ),
            {
                "org": ORG_A,
                "col": COL_A,
                "date_from": MARCH_FROM,
                "date_to": MARCH_TO,
            },
        ).all()
    cycles = sorted(int(row[1]) for row in rows)
    assert cycles == [10, 10, 13, 13]

    assert cycle["samples"] == 4
    assert cycle["median_days"] == 11.5  # (10 + 13) / 2
    assert cycle["max_days"] == 13
    assert cycle["published_episodes"] == 5
    assert cycle["missing_stage_log"] == 1
    assert cycle["median_days"] == EXPECTED["cycle"]["median_days"]


def test_overview_cycle_uses_first_editing_transition(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response, _ = _overview(client, viewer_headers)
    assert response.status_code == 200
    # E1 recorded on 2026-02-20 and switched to editing again on 2026-02-25;
    # the later transition must not shorten the 10 day cycle.
    assert response.json()["production_cycle"]["median_days"] == 11.5


def test_overview_cycle_ignores_non_editing_transitions(
    client: TestClient, viewer_headers: dict[str, str], engine: Engine
) -> None:
    # Negative control: demote E2's only editing transition to a recording
    # transition. The episode must lose its cycle (None) and drop out of the
    # sample, which proves the number is computed and not hard coded.
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE podcast_workflow_logs SET to_stage = 'recording' "
                "WHERE entity_id = :episode AND action = 'stage_change' "
                "AND to_stage = 'editing'"
            ),
            {"episode": E2},
        )

    response, _ = _overview(client, viewer_headers)
    assert response.status_code == 200, response.text
    cycle = response.json()["production_cycle"]
    assert cycle["samples"] == 3
    # Remaining cycles are 10, 10 and 13 (E2 was one of the 13 day episodes).
    assert cycle["median_days"] == 10.0
    assert cycle["max_days"] == 13
    assert cycle["missing_stage_log"] == 2


def test_overview_column_filter_and_unknown_column(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    all_columns = client.get(
        URL,
        params={"from": str(MARCH_FROM), "to": str(MARCH_TO)},
        headers=viewer_headers,
    )
    assert all_columns.status_code == 200, all_columns.text
    assert all_columns.json()["totals"]["plays"] == EXPECTED["march_all_columns"]["plays"]
    assert all_columns.json()["totals"]["plays"] == 1329  # 330 + 999
    assert all_columns.json()["range"]["column"] is None

    other = client.get(
        URL,
        params={"from": str(MARCH_FROM), "to": str(MARCH_TO), "column": "industry-insight"},
        headers=viewer_headers,
    )
    assert other.status_code == 200, other.text
    assert other.json()["totals"]["plays"] == 999

    unknown = client.get(
        URL,
        params={"from": str(MARCH_FROM), "to": str(MARCH_TO), "column": "no-such-column"},
        headers=viewer_headers,
    )
    assert unknown.status_code == 422, unknown.text
    assert unknown.json()["detail"]["code"] == "unknown_column"


def test_overview_range_longer_than_366_days_is_rejected(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    too_long = client.get(
        URL,
        params={"from": "2025-03-30", "to": "2026-03-31"},
        headers=viewer_headers,
    )
    assert too_long.status_code == 422, too_long.text
    detail = too_long.json()["detail"]
    assert detail["code"] == "range_too_long"
    assert detail["max_days"] == 366
    assert detail["requested_days"] == 367

    exactly_366 = client.get(
        URL,
        params={"from": "2025-03-31", "to": "2026-03-31"},
        headers=viewer_headers,
    )
    assert exactly_366.status_code == 200, exactly_366.text
    assert exactly_366.json()["range"]["days"] == 366

    inverted = client.get(
        URL,
        params={"from": "2026-03-31", "to": "2026-03-01"},
        headers=viewer_headers,
    )
    assert inverted.status_code == 422, inverted.text
    assert inverted.json()["detail"]["code"] == "invalid_range"

    malformed = client.get(
        URL,
        params={"from": "2026-13-01", "to": "2026-03-31"},
        headers=viewer_headers,
    )
    assert malformed.status_code == 422, malformed.text


def test_overview_requires_role(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    params = {"from": str(MARCH_FROM), "to": str(MARCH_TO)}

    anonymous = client.get(URL, params=params)
    assert anonymous.status_code == 401, anonymous.text
    assert anonymous.json()["detail"]["code"] == "missing_credentials"

    low_role = client.get(
        URL,
        params=params,
        headers={**viewer_headers, "X-User-Role": "member"},
    )
    assert low_role.status_code == 403, low_role.text
    assert low_role.json()["detail"]["code"] == "role_not_allowed"

    editor = client.get(
        URL,
        params=params,
        headers={**viewer_headers, "X-User-Role": "podcast_editor"},
    )
    assert editor.status_code == 200, editor.text

    bad_uuid = client.get(
        URL,
        params=params,
        headers={**viewer_headers, "X-Org-Id": "not-a-uuid"},
    )
    assert bad_uuid.status_code == 401, bad_uuid.text