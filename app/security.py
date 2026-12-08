"""Gateway signature verification.

The statistics API sits behind the platform S2-IAM gateway. In production every
request must carry an HMAC-SHA256 signature that binds the HTTP method, the
request path, a timestamp, the SHA-256 of the request body (empty for these
GET-only endpoints) and the identity claims. A caller therefore cannot invent
X-User-Role: podcast_admin, and a signature captured for one endpoint cannot be
replayed against another one.

Only PODCAST_AUTH_MODE=dev, used for local integration, accepts bare headers.
PODCAST_GATEWAY_SECRET is an environment variable name; its value is read from
os.environ and never stored in the repository.

Signature input (length-prefixed fields, newline separated, UTF-8):

    {len(method)}:{method}\n{len(path)}:{path}\n{timestamp}\n{body_sha256}\n
    {len(org)}:{org}\n{len(user)}:{user}\n{len(role)}:{role}

Length prefixes remove the ambiguity of plain newline joining: a newline inside
one field can no longer be shifted into the next field to keep the digest stable.

The header carries the lowercase hex digest:

    X-Gateway-Signature: <hex hmac-sha256(PODCAST_GATEWAY_SECRET, payload)>
    X-Gateway-Timestamp: <unix seconds, or an ISO-8601 instant>

Timestamp comparison is done in timezone-aware UTC: a naive ISO value is
interpreted as UTC, an aware value is converted to UTC. Values outside
  +/- 300 seconds are rejected, which bounds replay.
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timezone

from fastapi import HTTPException

from .config import MAX_CLOCK_SKEW_SECONDS

SIGNATURE_HEADER = "X-Gateway-Signature"
TIMESTAMP_HEADER = "X-Gateway-Timestamp"
EMPTY_BODY_SHA256 = hashlib.sha256(b"").hexdigest()


def now_utc() -> datetime:
    """Timezone-aware UTC clock; never use naive datetime.utcnow()."""
    return datetime.now(timezone.utc)


def signature_payload(
    method: str,
    path: str,
    timestamp: str,
    body_sha256: str,
    org_id: str,
    user_id: str,
    role: str,
) -> str:
    return (
        f"{len(method)}:{method}\n"
        f"{len(path)}:{path}\n"
        f"{timestamp}\n"
        f"{body_sha256}\n"
        f"{len(org_id)}:{org_id}\n"
        f"{len(user_id)}:{user_id}\n"
        f"{len(role)}:{role}"
    )


def compute_signature(
    secret: str,
    method: str,
    path: str,
    timestamp: str,
    body_sha256: str,
    org_id: str,
    user_id: str,
    role: str,
) -> str:
    payload = signature_payload(
        method, path, timestamp, body_sha256, org_id, user_id, role
    ).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def parse_timestamp(value: str) -> datetime:
    """Parse epoch seconds or ISO-8601 into an aware UTC datetime.

    A naive ISO value is treated as UTC; an aware value keeps its instant and is
    normalised to UTC. Anything else is rejected as an invalid signature.
    """
    text = value.strip()
    try:
        if text.lstrip("-").isdigit():
            return datetime.fromtimestamp(int(text), tz=timezone.utc)
        iso = text[:-1] + "+00:00" if text.endswith("Z") else text
        parsed = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        raise _reject("invalid_signature", "signature timestamp is not a valid instant")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _reject(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=401, detail={"code": code, "message": message})


def verify_request_signature(
    secret: str,
    method: str,
    path: str,
    body_sha256: str,
    org_id: str,
    user_id: str,
    role: str,
    timestamp: str | None,
    signature: str | None,
    now: int | None = None,
) -> None:
    """Raise 401 unless the signature matches and the timestamp is fresh."""
    if not signature or not timestamp:
        raise _reject(
            "missing_signature",
            f"{SIGNATURE_HEADER} and {TIMESTAMP_HEADER} are required",
        )
    issued_at = parse_timestamp(timestamp)
    current = datetime.fromtimestamp(now, tz=timezone.utc) if now is not None else now_utc()
    if abs((current - issued_at).total_seconds()) > MAX_CLOCK_SKEW_SECONDS:
        raise _reject(
            "signature_expired",
            f"signature timestamp is outside the {MAX_CLOCK_SKEW_SECONDS}s window",
        )

    expected = compute_signature(
        secret, method, path, timestamp, body_sha256, org_id, user_id, role
    )
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise _reject("invalid_signature", "gateway signature does not match")