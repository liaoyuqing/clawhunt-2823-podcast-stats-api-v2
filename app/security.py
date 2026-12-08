"""Gateway signature verification.

The statistics API sits behind the platform gateway. In production every request
must carry an HMAC-SHA256 signature over identity headers plus a timestamp, so a
caller cannot simply invent X-User-Role: podcast_admin. Only PODCAST_AUTH_MODE=dev,
used for local integration, accepts bare headers.

Signature input (newline separated, UTF-8):

    {org_id}\n{user_id}\n{role}\n{timestamp}

and the header carries the lowercase hex digest:

    X-Gateway-Signature: <hex hmac-sha256(PODCAST_GATEWAY_SECRET, payload)>
    X-Gateway-Timestamp: <unix seconds>

Timestamps outside +/- 300 seconds are rejected, which bounds replay.
"""
from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import HTTPException

from .config import MAX_CLOCK_SKEW_SECONDS

SIGNATURE_HEADER = "X-Gateway-Signature"
TIMESTAMP_HEADER = "X-Gateway-Timestamp"


def signature_payload(org_id: str, user_id: str, role: str, timestamp: str) -> str:
    return f"{org_id}\n{user_id}\n{role}\n{timestamp}"


def compute_signature(
    secret: str, org_id: str, user_id: str, role: str, timestamp: str
) -> str:
    payload = signature_payload(org_id, user_id, role, timestamp).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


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
    try:
        issued_at = int(timestamp)
    except (TypeError, ValueError):
        raise _reject("invalid_signature", "signature timestamp is not an integer")

    current = int(time.time()) if now is None else int(now)
    if abs(current - issued_at) > MAX_CLOCK_SKEW_SECONDS:
        raise _reject(
            "signature_expired",
            f"signature timestamp is outside the {MAX_CLOCK_SKEW_SECONDS}s window",
        )

    expected = compute_signature(secret, org_id, user_id, role, timestamp)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise _reject("invalid_signature", "gateway signature does not match")