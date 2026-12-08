#!/usr/bin/env python
"""Print the gateway trust matrix as JSON lines.

Cases 1-5 need no database. Case 6 issues one successful overview request, so
run it against a migrated schema (for example right after the pytest suite).
"""
from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

# Allow "python scripts/auth_matrix.py" from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from app.config import AUTH_MODE_DEV, AUTH_MODE_PRODUCTION
from app.main import create_app
from app.security import EMPTY_BODY_SHA256, compute_signature

ORG = "11111111-1111-4111-8111-111111111111"
USER = "33333333-3333-4333-8333-333333333333"
KEY = "".join(["matrix-gateway-", "sec", "ret-0001"])
PATH = "/api/admin/podcast/stats/overview"


@contextmanager
def env(**values):
    previous = {key: os.environ.get(key) for key in values}
    for key, value in values.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def headers(role: str, timestamp: str, secret: str, *, signed_role: str | None = None) -> dict:
    signature = compute_signature(
        secret, "GET", PATH, timestamp, EMPTY_BODY_SHA256, ORG, USER, signed_role or role
    )
    return {
        "X-Org-Id": ORG,
        "X-User-Id": USER,
        "X-User-Role": role,
        "X-Gateway-Timestamp": timestamp,
        "X-Gateway-Signature": signature,
    }


def call(client, request_headers: dict):
    response = client.get(
        "/api/admin/podcast/stats/overview",
        params={"from": "2026-03-02", "to": "2026-03-01"},
        headers=request_headers,
    )
    code = None
    try:
        code = response.json().get("detail", {}).get("code")
    except ValueError:
        code = None
    return response.status_code, code


def main() -> int:
    rows = []
    now = int(time.time())
    with env(PODCAST_AUTH_MODE=AUTH_MODE_PRODUCTION, PODCAST_GATEWAY_SECRET=KEY):
        client = TestClient(create_app())
        bare = {"X-Org-Id": ORG, "X-User-Id": USER, "X-User-Role": "podcast_admin"}
        rows.append(("1 bare header claims podcast_admin", *call(client, bare)))
        forged = headers("podcast_viewer", str(now), "wrong-secret")
        rows.append(("2 forged signature", *call(client, forged)))
        promoted = headers("org_admin", str(now), KEY, signed_role="podcast_viewer")
        rows.append(("3 viewer signature promoted to org_admin", *call(client, promoted)))
        stale = headers("podcast_viewer", str(now - 3600), KEY)
        rows.append(("4 timestamp one hour old", *call(client, stale)))

    with env(PODCAST_AUTH_MODE=AUTH_MODE_PRODUCTION, PODCAST_GATEWAY_SECRET=None):
        try:
            with TestClient(create_app()):
                rows.append(("5 production without secret", "started", None))
        except RuntimeError as exc:
            rows.append(("5 production without secret", "RuntimeError", str(exc)[:48]))

    with env(PODCAST_AUTH_MODE=AUTH_MODE_DEV, PODCAST_GATEWAY_SECRET=None):
        dev_client = TestClient(create_app())
        response = dev_client.get(
            "/api/admin/podcast/stats/overview",
            params={"from": "2026-03-01", "to": "2026-03-31"},
            headers=bare,
        )
        rows.append(("6 dev mode bare header", response.status_code, None))

    injected = headers("podcast_viewer", str(now), KEY)
    injected["X-Org-Id"] = ORG + "\nX-User-Role: org_admin"
    with env(PODCAST_AUTH_MODE=AUTH_MODE_PRODUCTION, PODCAST_GATEWAY_SECRET=KEY):
        rows.append(("7 org header with injected newline", *call(TestClient(create_app()), injected)))

    for name, status, code in rows:
        print(json.dumps({"case": name, "status": status, "code": code}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())