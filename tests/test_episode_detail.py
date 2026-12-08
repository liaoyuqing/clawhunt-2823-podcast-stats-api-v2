"""Episode detail endpoint: series, sources, retention, conversions, scope."""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from tests.fixtures_data import E1, E7, MARCH_FROM, MARCH_TO

URL = "/api/admin/podcast/stats/episodes/{episode_id}"
PUBLISHED = date(2026, 3, 2)


def _detail(
    client: TestClient,
    headers: dict[str, str],
    episode_id: str = str(E1),
    params: dict[str, str] | None = None,
):
    return client.get(
        URL.format(episode_id=episode_id),
        params=params if params is not None else {"start": str(MARCH_FROM), "end": str(MARCH_TO)},
        headers=headers,
    )


def test_episode_detail_series_sources_retention_and_conversions(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response = _detail(client, viewer_headers)
    assert response.status_code == 200, response.text
    body = response.json()

    episode = body["episode"]
    assert episode["episode_id"] == str(E1)
    assert episode["column"] == "founder-talk"
    assert episode["production_stage"] == "published"
    assert episode["cycle_days"] == 10

    totals = body["totals"]
    assert totals["plays"] == 200
    assert totals["unique_listeners"] == 160
    assert totals["listen_seconds"] == 60000
    assert totals["completion_rate"] == 50.0
    assert totals["new_subscriptions"] == 2
    assert totals["intro_requests"] == 2

    trend = body["trend"]
    assert len(trend) == 31
    assert [point["plays"] for point in trend[:3]] == [120, 80, 0]
    assert [point["completion_rate"] for point in trend[:3]] == [50.0, 50.0, 0.0]

    assert body["source_distribution"] == {
        "mini_program": 130,
        "official_account": 40,
        "website": 30,
    }
    sources = body["sources"]
    assert [(row["source"], row["plays"], row["share_pct"]) for row in sources] == [
        ("mini_program", 130, 65.0),
        ("official_account", 40, 20.0),
        ("website", 30, 15.0),
    ]
    assert round(sum(row["share_pct"] for row in sources), 2) == 100.0

    retention = body["retention"]
    assert [row["bucket"] for row in retention] == list(range(1, 11))
    assert [row["listeners"] for row in retention] == [200, 180, 160, 150, 140, 120, 100, 80, 60, 40]
    assert retention[0]["rate_pct"] == 100.0
    assert retention[-1]["rate_pct"] == 20.0
    assert retention[5]["rate_pct"] == 60.0

    conversions = body["conversions"]
    assert conversions == {
        "direct_intro_requests": 1,
        "assisted_intro_requests": 1,
        "total_intro_requests": 2,
    }


def test_default_window_starts_at_publish_date(client: TestClient, viewer_headers: dict[str, str]) -> None:
    today = datetime.now(timezone.utc).date()
    response = _detail(client, viewer_headers, params={})
    assert response.status_code == 200, response.text
    body = response.json()
    window = body["range"]
    assert window["start"] == str(PUBLISHED)
    assert window["end"] == str(today)
    assert window["days"] == (today - PUBLISHED).days + 1
    assert len(body["trend"]) == window["days"]
    assert "source_distribution" in body
    assert "from" not in window and "to" not in window


def test_start_only_keeps_default_end(client: TestClient, viewer_headers: dict[str, str]) -> None:
    today = datetime.now(timezone.utc).date()
    start = date(2026, 3, 10)
    response = _detail(client, viewer_headers, params={"start": str(start)})
    assert response.status_code == 200, response.text
    window = response.json()["range"]
    assert window["start"] == str(start)
    assert window["end"] == str(today)
    assert window["days"] == (today - start).days + 1


def test_inverted_window_is_422_invalid_window(client: TestClient, viewer_headers: dict[str, str]) -> None:
    response = _detail(
        client, viewer_headers, params={"start": "2026-03-10", "end": "2026-03-05"}
    )
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_window"
    assert detail["start"] == "2026-03-10"
    assert detail["end"] == "2026-03-05"


def test_episode_detail_hides_other_org(
    client: TestClient, other_org_headers: dict[str, str]
) -> None:
    response = _detail(client, other_org_headers)
    assert response.status_code == 404, response.text
    assert response.json()["detail"]["code"] == "episode_not_found"


def test_episode_detail_unknown_and_deleted_episode(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    unknown = _detail(client, viewer_headers, "a0000000-0000-4000-8000-00000000ffff")
    assert unknown.status_code == 404, unknown.text

    deleted = _detail(client, viewer_headers, str(E7))
    assert deleted.status_code == 404, deleted.text

    malformed = _detail(client, viewer_headers, "not-a-uuid")
    assert malformed.status_code == 422, malformed.text


def test_episode_detail_range_cap(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response = _detail(
        client, viewer_headers, params={"start": "2025-03-30", "end": "2026-03-31"}
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "range_too_long"


def test_episode_detail_requires_role(
    client: TestClient
) -> None:
    response = client.get(
        URL.format(episode_id=str(E1)),
        params={"start": str(MARCH_FROM), "end": str(MARCH_TO)},
    )
    assert response.status_code == 401, response.text