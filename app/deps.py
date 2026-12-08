"""Request identity.

In production the gateway signs the identity headers and we verify that
signature (see app/security.py); a caller cannot promote itself by writing a
role it does not own. PODCAST_AUTH_MODE=dev accepts bare headers for local
integration only and is announced with a startup warning.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Header, HTTPException, Request

from .config import AUTH_MODE_DEV, load_settings
from .security import (
    EMPTY_BODY_SHA256,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    verify_request_signature,
)

ROLE_RANK = {
    "podcast_viewer": 10,
    "podcast_editor": 20,
    "podcast_admin": 30,
    "org_admin": 40,
}
REQUIRED_RANK = ROLE_RANK["podcast_viewer"]


@dataclass(frozen=True)
class Principal:
    org_id: uuid.UUID
    user_id: uuid.UUID
    role: str

    @property
    def rank(self) -> int:
        return ROLE_RANK[self.role]


def _unauthorized(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=401, detail={"code": code, "message": message})


def _forbidden(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=403, detail={"code": code, "message": message})


def get_principal(
    request: Request,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_gateway_signature: str | None = Header(default=None, alias=SIGNATURE_HEADER),
    x_gateway_timestamp: str | None = Header(default=None, alias=TIMESTAMP_HEADER),
) -> Principal:
    settings = load_settings()
    if not x_org_id or not x_user_id or not x_user_role:
        raise _unauthorized(
            "missing_credentials",
            "X-Org-Id, X-User-Id and X-User-Role are required",
        )
    try:
        org_id = uuid.UUID(x_org_id)
        user_id = uuid.UUID(x_user_id)
    except (ValueError, AttributeError, TypeError):
        raise _unauthorized("invalid_credentials", "X-Org-Id and X-User-Id must be UUIDs")

    role = x_user_role.strip()
    if role not in ROLE_RANK:
        raise _forbidden("role_not_allowed", f"unknown role: {role}")

    if settings.auth_mode != AUTH_MODE_DEV:
        # Production: the gateway must have signed this exact identity tuple.
        verify_request_signature(
            settings.gateway_secret,
            request.method,
            request.url.path,
            EMPTY_BODY_SHA256,
            str(org_id),
            str(user_id),
            role,
            x_gateway_timestamp,
            x_gateway_signature,
        )

    principal = Principal(org_id=org_id, user_id=user_id, role=role)
    if principal.rank < REQUIRED_RANK:
        raise _forbidden(
            "insufficient_role",
            "podcast_viewer role or above is required",
        )
    return principal