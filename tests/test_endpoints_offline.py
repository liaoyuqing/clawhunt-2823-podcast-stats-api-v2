"""Offline, database-free tests over the real FastAPI routes.

The database dependency is replaced with an in-memory fake that returns a fixed
row set. These tests exercise routing, status codes, response models, sorting and
paging without a PostgreSQL connection. They do not claim to prove SQL aggregate
semantics: percentile/date_trunc behaviour is covered by the PostgreSQL 16 suite.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import AUTH_MODE_PRODUCTION
from app.db import get_session
from app.main import app

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
USER = uuid.UUID("33333333-3333-4333-8333-333333333333")
EP1 = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
EP2 = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000002")
EP3 = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000003")
EP_MISSING = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000099")
DEV_HEADERS = {"X-Org-Id": str(ORG), "X-User-Id": str(USER), "X-User-Role": "podcast_viewer"}
DAY = lambda d: datetime(d.year, d.month, d.day, 9, 0, tzinfo=timezone.utc)


class Row(tuple):
    """Tuple that also exposes column names as attributes, like SQLAlchemy Row."""

    def __new__(cls, values, **attrs):
        obj = super().__new__(cls, values)
        obj._attrs = attrs
        return obj

    def __getattr__(self, name):
        try:
            return self._attrs[name]
        except KeyError:
            raise AttributeError(name) from None


class FakeResult:
    def __init__(self, rows):
        self._rows = list(rows)

    def one(self):
        return self._rows[0]

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None


EPISODES = {
    EP1: SimpleNamespace(
        id=EP1, title="Episode one", column_id=None, production_stage="published",
        published_at=DAY(date(2026, 3, 2)),
    ),
    EP2: SimpleNamespace(
        id=EP2, title="Episode two", column_id=None, production_stage="published",
        published_at=DAY(date(2026, 3, 4)),
    ),
}

RANKING = [
    Row((EP1, "Episode one", DAY(date(2026, 3, 2)), 100, 70, 3000, 60.0, 1, 5),
        episode_id=EP1, title="Episode one", published_at=DAY(date(2026, 3, 2)),
        plays=100, unique_listeners=70, listen_seconds=3000,
        completion_rate=60.0, intro_requests=1, cycle_days=5),
    Row((EP2, "Episode two", DAY(date(2026, 3, 4)), 50, 30, 1200, 40.0, 3, None),
        episode_id=EP2, title="Episode two", published_at=DAY(date(2026, 3, 4)),
        plays=50, unique_listeners=30, listen_seconds=1200,
        completion_rate=40.0, intro_requests=3, cycle_days=None),
    Row((EP3, "Episode three", DAY(date(2026, 3, 4)), 50, 20, 900, 20.0, 0, None),
        episode_id=EP3, title="Episode three", published_at=DAY(date(2026, 3, 4)),
        plays=50, unique_listeners=20, listen_seconds=900,
        completion_rate=20.0, intro_requests=0, cycle_days=None),
]


class FakeSession:
    """Fixed row set keyed by the compiled statement shape."""

    def execute(self, stmt):
        return FakeResult(self._rows(stmt))

    def scalar(self, stmt):
        rows = self._rows(stmt)
        return rows[0][0] if rows else None

    def get(self, model, ident):
        return None

    def _rows(self, stmt):
        sql = " ".join(str(stmt).lower().split())
        params = getattr(stmt, "compile", lambda: None)()
        params = getattr(params, "params", {}) if params is not None else {}
        if "from podcast_columns" in sql:
            return []
        if "left outer join" in sql and "podcast_episodes.id" in sql:
            return RANKING
        if "from podcast_listen_source_daily" in sql:
            return [Row(("mini_program", 60)), Row(("website", 40))]
        if "from podcast_retention_buckets" in sql:
            return [Row((index, 100 - index * 5)) for index in range(1, 11)]
        if "group by podcast_conversions.attribution" in sql:
            return [Row(("direct", 1)), Row(("assisted", 1))]
        if "group by date(podcast_conversions.occurred_at)" in sql:
            return [Row((date(2026, 3, 1), 2))]
        if "from podcast_conversions" in sql and "count(*)" in sql:
            return [Row((2,))]
        if "group by date(podcast_subscriptions.subscribed_at)" in sql:
            return [Row((date(2026, 3, 2), 2))]
        if "from podcast_subscriptions" in sql:
            return [Row((2,))]
        if "group by podcast_listen_daily.stat_date" in sql:
            return [
                Row((date(2026, 3, 1), 30, 20, 600, 15)),
                Row((date(2026, 3, 3), 10, 5, 120, 5)),
            ]
        if "sum(podcast_listen_daily.plays)" in sql:
            return [Row((40, 25, 720, 20))]
        if "percentile_cont" in sql:
            # The SQL median path: (median, max, samples) over usable cycles.
            return [Row((5.0, 5, 1))]
        if "filter (where" in sql:
            # (published_episodes, missing_stage_log) on the same subquery.
            return [Row((2, 1))]
        if "min(podcast_workflow_logs.created_at)" in sql and "date(podcast_episodes.published_at)" in sql:
            return [Row((date(2026, 3, 2), 5)), Row((date(2026, 3, 4), None))]
        if "min(podcast_workflow_logs.created_at)" in sql:
            return [Row((DAY(date(2026, 2, 25)),))]
        if "from podcast_episodes" in sql and "count(*)" in sql:
            return [Row((2,))]
        if "from podcast_episodes" in sql:
            for value in params.values():
                if isinstance(value, uuid.UUID) and value in EPISODES:
                    return [Row((EPISODES[value],))]
            return []
        raise AssertionError(f"offline fake does not know this statement: {sql[:200]}")


@pytest.fixture()
def offline_client():
    app.dependency_overrides[get_session] = lambda: FakeSession()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_session, None)


def _get(client, path, params, headers=None):
    return client.get(path, params=params, headers=HEADERS if headers is None else headers)


HEADERS = DEV_HEADERS


def test_overview_is_served_without_a_database(offline_client):
    response = _get(offline_client, "/api/admin/podcast/stats/overview",
                    {"from": "2026-03-01", "to": "2026-03-05"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["totals"]["plays"] == 40
    assert body["totals"]["completion_rate"] == 50.0
    assert body["totals"]["new_subscriptions"] == 2
    assert len(body["trend"]) == 5
    assert [point["plays"] for point in body["trend"]] == [30, 0, 10, 0, 0]
    assert body["production_cycle"] == {
        "median_days": 5.0, "max_days": 5, "samples": 1,
        "published_episodes": 2, "missing_stage_log": 1,
    }
    assert body["comparison"]["plays"]["change_pct"] == 0.0


def test_ranking_sorts_and_pages_without_a_database(offline_client):
    base = {"from": "2026-03-01", "to": "2026-03-05"}
    plays = _get(offline_client, "/api/admin/podcast/stats/episodes", {**base, "sort": "plays"}).json()
    assert [row["episode_id"] for row in plays["items"]] == [str(EP1), str(EP2), str(EP3)]
    rates = _get(offline_client, "/api/admin/podcast/stats/episodes", {**base, "sort": "completion_rate"}).json()
    assert [row["completion_rate"] for row in rates["items"]] == [60.0, 40.0, 20.0]
    intros = _get(offline_client, "/api/admin/podcast/stats/episodes", {**base, "sort": "intro_requests"}).json()
    assert [row["intro_requests"] for row in intros["items"]] == [3, 1, 0]
    page2 = _get(offline_client, "/api/admin/podcast/stats/episodes",
                 {**base, "page": 2, "page_size": 2}).json()
    assert page2["total"] == 3 and page2["total_pages"] == 2
    assert [row["rank"] for row in page2["items"]] == [3]


def test_episode_detail_shape_without_a_database(offline_client):
    response = _get(offline_client, f"/api/admin/podcast/stats/episodes/{EP1}",
                    {"start": "2026-03-01", "end": "2026-03-05"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["episode"]["cycle_days"] == 5
    assert [point["bucket"] for point in body["retention"]] == list(range(1, 11))
    assert body["source_distribution"] == {"mini_program": 60, "website": 40}
    assert body["range"]["start"] == "2026-03-01" and body["range"]["end"] == "2026-03-05"
    assert [source["source"] for source in body["sources"]] == ["mini_program", "website"]
    assert body["sources"][0]["share_pct"] == 60.0
    assert body["conversions"] == {"direct_intro_requests": 1, "assisted_intro_requests": 1, "total_intro_requests": 2}


def test_unknown_episode_is_404_without_a_database(offline_client):
    response = _get(offline_client, f"/api/admin/podcast/stats/episodes/{EP_MISSING}",
                    {"start": "2026-03-01", "end": "2026-03-05"})
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "episode_not_found"


def test_production_signature_is_enforced_without_a_database(monkeypatch):
    monkeypatch.setenv("PODCAST_AUTH_MODE", AUTH_MODE_PRODUCTION)
    monkeypatch.setenv("PODCAST_GATEWAY_SECRET", "unit-test-gateway-secret-1")
    app.dependency_overrides[get_session] = lambda: FakeSession()
    try:
        with TestClient(app) as test_client:
            response = test_client.get(
                "/api/admin/podcast/stats/overview",
                params={"from": "2026-03-01", "to": "2026-03-05"},
                headers=DEV_HEADERS,
            )
    finally:
        app.dependency_overrides.pop(get_session, None)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "missing_signature"


def test_low_role_is_403_without_a_database(offline_client):
    headers = {**DEV_HEADERS, "X-User-Role": "podcast_guest"}
    response = _get(offline_client, "/api/admin/podcast/stats/overview",
                    {"from": "2026-03-01", "to": "2026-03-05"}, headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "role_not_allowed"


def test_367_days_is_422_without_a_database(offline_client):
    response = _get(offline_client, "/api/admin/podcast/stats/overview",
                    {"from": "2025-02-28", "to": "2026-03-01"})
    assert response.status_code == 422
    body = response.json()["detail"]
    assert body["code"] == "range_too_long"
    assert body["requested_days"] == 367