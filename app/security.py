"""Gateway signature verification.

The statistics API sits behind the platform gateway. In production every request
must carry an HMAC-SHA256 signature over identity headers plus a timestamp, so a
caller cannot simply invent X-User-Role: podcast_admin. Only PODCAST_AUTH_MODE=dev,
used for local integration, accepts bare headers.

Signature input (length-prefixed fields, newline separated, UTF-8):

    {len(org)}:{org}\n{len(user)}:{user}\n{len(role)}:{role}\n{timestamp}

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
import time
from datetime import datetime, timezone

from fastapi import HTTPException

from .config import MAX_CLOCK_SKEW_SECONDS

SIGNATURE_HEADER = "X-Gateway-Signature"
TIMESTAMP_HEADER = "X-Gateway-Timestamp"


def now_utc() -> datetime:
    """Timezone-aware UTC clock; never use naive datetime.utcnow()."""
    return datetime.now(timezone.utc)


def signature_payload(org_id: str, user_id: str, role: str, timestamp: str) -> str:
    return (
        f"{len(org_id)}:{org_id}\n"
        f"{len(user_id)}:{user_id}\n"
        f"{len(role)}:{role}\n"
        f"{timestamp}"
    )


def compute_signature(
    secret: str, org_id: str, user_id: str, role: str, timestamp: str
) -> str:
    payload = signature_payload(org_id, user_id, role, timestamp).encode("utf-8")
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

    expected = compute_signature(secret, org_id, user_id, role, timestamp)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise _reject("invalid_signature", "gateway signature does not match")