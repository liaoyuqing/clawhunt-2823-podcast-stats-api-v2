"""Episode ranking endpoint: sorting, pagination, scope and validation."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.fixtures_data import MARCH_FROM, MARCH_TO

URL = "/api/admin/podcast/stats/episodes"


def _rank(client: TestClient, headers: dict[str, str], **params: object):
    query = {"from": str(MARCH_FROM), "to": str(MARCH_TO), "column": "founder-talk"}
    query.update({key: str(value) for key, value in params.items()})
    return client.get(URL, params=query, headers=headers)


def test_ranking_default_sort_by_plays(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response = _rank(client, viewer_headers)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["sort"] == "plays"
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert body["total"] == 4
    assert body["total_pages"] == 1
    assert [item["plays"] for item in body["items"]] == [200, 80, 40, 10]
    assert [item["episode_id"][-4:] for item in body["items"]] == ["0001", "0002", "0003", "0006"]
    assert [item["rank"] for item in body["items"]] == [1, 2, 3, 4]
    assert [item["cycle_days"] for item in body["items"]] == [10, 13, 10, None]


def test_ranking_pagination(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response = _rank(client, viewer_headers, page=2, page_size=2)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["total"] == 4
    assert body["total_pages"] == 2
    assert [item["rank"] for item in body["items"]] == [3, 4]
    assert [item["episode_id"][-4:] for item in body["items"]] == ["0003", "0006"]

    empty = _rank(client, viewer_headers, page=3, page_size=2)
    assert empty.status_code == 200, empty.text
    assert empty.json()["items"] == []


def test_ranking_sort_by_completion_rate_with_tiebreak(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response = _rank(client, viewer_headers, sort="completion_rate")
    assert response.status_code == 200, response.text
    items = response.json()["items"]

    assert [item["completion_rate"] for item in items] == [50.0, 50.0, 43.75, 20.0]
    # Same rate -> ascending episode id keeps the order deterministic.
    assert [item["episode_id"][-4:] for item in items] == ["0001", "0003", "0002", "0006"]


def test_ranking_sort_by_intro_requests(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response = _rank(client, viewer_headers, sort="intro_requests")
    assert response.status_code == 200, response.text
    items = response.json()["items"]

    assert [item["intro_requests"] for item in items] == [2, 1, 1, 0]
    assert [item["episode_id"][-4:] for item in items] == ["0001", "0002", "0003", "0006"]


def test_ranking_totals_match_overview(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    ranking = _rank(client, viewer_headers).json()
    overview = client.get(
        "/api/admin/podcast/stats/overview",
        params={"from": str(MARCH_FROM), "to": str(MARCH_TO), "column": "founder-talk"},
        headers=viewer_headers,
    ).json()
    assert ranking["totals"] == overview["totals"]


def test_ranking_rejects_illegal_sort_and_page(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    bad_sort = _rank(client, viewer_headers, sort="shares")
    assert bad_sort.status_code == 422, bad_sort.text
    assert bad_sort.json()["detail"]["code"] == "invalid_sort"
    assert bad_sort.json()["detail"]["allowed"] == ["plays", "completion_rate", "intro_requests"]

    bad_page = _rank(client, viewer_headers, page=0)
    assert bad_page.status_code == 422, bad_page.text
    assert bad_page.json()["detail"]["code"] == "invalid_page"

    bad_size = _rank(client, viewer_headers, page_size=101)
    assert bad_size.status_code == 422, bad_size.text
    assert bad_size.json()["detail"]["code"] == "invalid_page_size"

    not_a_number = _rank(client, viewer_headers, page="first")
    assert not_a_number.status_code == 422, not_a_number.text


def test_ranking_is_scoped_to_the_caller_org(
    client: TestClient, other_org_headers: dict[str, str]
) -> None:
    response = client.get(
        URL,
        params={"from": str(MARCH_FROM), "to": str(MARCH_TO)},
        headers=other_org_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["episode_id"][-4:] == "0009"
    assert body["items"][0]["plays"] == 777


def test_ranking_range_cap(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    response = client.get(
        URL,
        params={"from": "2025-03-30", "to": "2026-03-31"},
        headers=viewer_headers,
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "range_too_long"
