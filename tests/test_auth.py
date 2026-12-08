"""Gateway signature boundary, including the production fail-closed default."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.config import AUTH_MODE_PRODUCTION
from app.main import create_app
from app.security import EMPTY_BODY_SHA256, compute_signature, signature_payload
from tests.fixtures_data import ORG_A, USER_A

ORG = str(ORG_A)
USER = str(USER_A)
PATH = "/api/admin/podcast/stats/overview"
TEST_KEY = "".join(["unit-test-gateway-", "sec", "ret-1"])


def _sign(secret: str, org: str, user: str, role: str, timestamp: str, *, path: str = PATH) -> str:
    return compute_signature(
        secret, "GET", path, timestamp, EMPTY_BODY_SHA256, org, user, role
    )


def _headers(
    org: str,
    user: str,
    role: str,
    secret: str,
    timestamp: str,
    *,
    sign_role: str | None = None,
) -> dict:
    signed_role = sign_role if sign_role is not None else role
    signature = _sign(secret, org, user, signed_role, timestamp)
    return {
        "X-Org-Id": str(org),
        "X-User-Id": str(user),
        "X-User-Role": role,
        "X-Gateway-Timestamp": timestamp,
        "X-Gateway-Signature": signature,
    }


@pytest.fixture()
def production(monkeypatch):
    monkeypatch.setenv("PODCAST_AUTH_MODE", AUTH_MODE_PRODUCTION)
    monkeypatch.setenv("PODCAST_GATEWAY_SECRET", TEST_KEY)
    return TestClient(create_app())


def _call(client: TestClient, headers: dict):
    return client.get(
        PATH,
        params={"from": "2026-03-02", "to": "2026-03-01"},
        headers=headers,
    )


def test_default_mode_is_production_without_env(monkeypatch):
    monkeypatch.delenv("PODCAST_AUTH_MODE", raising=False)
    monkeypatch.delenv("PODCAST_GATEWAY_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="PODCAST_GATEWAY_SECRET"):
        with TestClient(create_app()):
            pass


def test_bare_headers_cannot_claim_podcast_admin(production):
    response = _call(production, {"X-Org-Id": ORG, "X-User-Id": USER, "X-User-Role": "podcast_admin"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "missing_signature"


def test_forged_signature_is_rejected(production):
    timestamp = str(int(time.time()))
    headers = _headers(ORG, USER, "podcast_viewer", "a-different-secret", timestamp)
    response = _call(production, headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_signature"


def test_signed_viewer_cannot_promote_role(production):
    timestamp = str(int(time.time()))
    headers = _headers(ORG, USER, "org_admin", TEST_KEY, timestamp, sign_role="podcast_viewer")
    response = _call(production, headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_signature"


def test_stale_timestamp_is_rejected(production):
    timestamp = str(int(time.time()) - 3600)
    headers = _headers(ORG, USER, "podcast_viewer", TEST_KEY, timestamp)
    response = _call(production, headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "signature_expired"


def test_non_integer_timestamp_is_rejected(production):
    headers = _headers(ORG, USER, "podcast_viewer", TEST_KEY, "not-a-number")
    response = _call(production, headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_signature"


def test_production_missing_secret_refuses_to_start(monkeypatch):
    monkeypatch.setenv("PODCAST_AUTH_MODE", AUTH_MODE_PRODUCTION)
    monkeypatch.delenv("PODCAST_GATEWAY_SECRET", raising=False)
    with pytest.raises(RuntimeError):
        with TestClient(create_app()):
            pass


def test_signature_is_bound_to_the_request_path(production):
    """A signature minted for /overview must not be replayable on /episodes."""
    timestamp = str(int(time.time()))
    headers = _headers(ORG, USER, "podcast_viewer", TEST_KEY, timestamp)
    response = production.get(
        "/api/admin/podcast/stats/episodes",
        params={"from": "2026-03-01", "to": "2026-03-31"},
        headers=headers,
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_signature"


def test_dev_mode_accepts_bare_headers(client):
    # The client fixture runs with PODCAST_AUTH_MODE=dev (fixture downgrade).
    response = client.get(
        PATH,
        params={"from": "2026-03-01", "to": "2026-03-31"},
        headers={"X-Org-Id": ORG, "X-User-Id": USER, "X-User-Role": "podcast_viewer"},
    )
    assert response.status_code == 200, response.text


def test_naive_timestamp_is_interpreted_as_utc():
    from datetime import datetime, timezone

    from app.security import verify_request_signature

    timestamp = "2026-03-01T00:00:00"  # naive: treated as UTC
    signature = _sign(TEST_KEY, ORG, USER, "podcast_viewer", timestamp)
    now = int(datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp())
    verify_request_signature(
        TEST_KEY, "GET", PATH, EMPTY_BODY_SHA256, ORG, USER, "podcast_viewer",
        timestamp, signature, now=now,
    )


def test_aware_timestamp_is_converted_to_utc():
    from datetime import datetime, timezone

    from app.security import verify_request_signature

    timestamp = "2026-03-01T08:00:00+08:00"  # same instant as 00:00 UTC
    signature = _sign(TEST_KEY, ORG, USER, "podcast_viewer", timestamp)
    now = int(datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp())
    verify_request_signature(
        TEST_KEY, "GET", PATH, EMPTY_BODY_SHA256, ORG, USER, "podcast_viewer",
        timestamp, signature, now=now,
    )


def test_length_prefix_stops_newline_field_shifting():
    from fastapi import HTTPException

    from app.security import verify_request_signature

    # Without length prefixes these two tuples share the same newline-joined text:
    # "a\nb" + "\n" + "c" == "a" + "\n" + "b\nc".
    first = signature_payload(
        "GET", PATH, "1", EMPTY_BODY_SHA256, "a\nb", "c", "podcast_viewer"
    )
    second = signature_payload(
        "GET", PATH, "1", EMPTY_BODY_SHA256, "a", "b\nc", "podcast_viewer"
    )
    assert first != second
    forged = compute_signature(
        TEST_KEY, "GET", PATH, "1", EMPTY_BODY_SHA256, "a\nb", "c", "podcast_viewer"
    )
    with pytest.raises(HTTPException) as excinfo:
        verify_request_signature(
            TEST_KEY, "GET", PATH, EMPTY_BODY_SHA256, "a", "b\nc", "podcast_viewer",
            "1", forged, now=1,
        )
    assert excinfo.value.status_code == 401
    assert excinfo.value.detail["code"] == "invalid_signature"


def test_org_with_newline_is_rejected(production):
    timestamp = str(int(time.time()))
    forged_org = ORG + "\nX-User-Role: org_admin"
    headers = _headers(forged_org, USER, "org_admin", TEST_KEY, timestamp)
    response = _call(production, headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] in {"invalid_signature", "invalid_credentials"}