"""Gateway signature boundary, including the production fail-closed default."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.config import AUTH_MODE_PRODUCTION
from app.main import create_app
from app.security import compute_signature
from tests.fixtures_data import ORG_A, USER_A

ORG = str(ORG_A)
USER = str(USER_A)


def _headers(org: str, user: str, role: str, secret: str, timestamp: str, *, sign_role: str | None = None) -> dict:
    signed_role = sign_role if sign_role is not None else role
    signature = compute_signature(secret, org, user, signed_role, timestamp)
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
    monkeypatch.setenv("PODCAST_GATEWAY_SECRET", "unit-test-gateway-secret-1")
    return TestClient(create_app())


def _call(client: TestClient, headers: dict):
    return client.get(
        "/api/admin/podcast/stats/overview",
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
    headers = _headers(ORG, USER, "org_admin", "unit-test-gateway-secret-1", timestamp, sign_role="podcast_viewer")
    response = _call(production, headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_signature"


def test_stale_timestamp_is_rejected(production):
    timestamp = str(int(time.time()) - 3600)
    headers = _headers(ORG, USER, "podcast_viewer", "unit-test-gateway-secret-1", timestamp)
    response = _call(production, headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "signature_expired"


def test_non_integer_timestamp_is_rejected(production):
    headers = _headers(ORG, USER, "podcast_viewer", "unit-test-gateway-secret-1", "not-a-number")
    response = _call(production, headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_signature"


def test_production_missing_secret_refuses_to_start(monkeypatch):
    monkeypatch.setenv("PODCAST_AUTH_MODE", AUTH_MODE_PRODUCTION)
    monkeypatch.delenv("PODCAST_GATEWAY_SECRET", raising=False)
    with pytest.raises(RuntimeError):
        with TestClient(create_app()):
            pass


def test_dev_mode_accepts_bare_headers(client):
    # The client fixture runs with PODCAST_AUTH_MODE=dev (fixture downgrade).
    response = client.get(
        "/api/admin/podcast/stats/overview",
        params={"from": "2026-03-01", "to": "2026-03-31"},
        headers={"X-Org-Id": ORG, "X-User-Id": USER, "X-User-Role": "podcast_viewer"},
    )
    assert response.status_code == 200, response.text