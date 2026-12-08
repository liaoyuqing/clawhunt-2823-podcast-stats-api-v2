"""Runtime settings. Every value comes from environment variables only."""
from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_SCHEMA = "podcast_stats"
MAX_RANGE_DAYS = 366

AUTH_MODE_PRODUCTION = "production"
AUTH_MODE_DEV = "dev"
AUTH_MODES = (AUTH_MODE_PRODUCTION, AUTH_MODE_DEV)
MIN_SECRET_LENGTH = 16
MAX_CLOCK_SKEW_SECONDS = 300


@dataclass(frozen=True)
class Settings:
    database_url: str
    db_schema: str
    auth_mode: str
    gateway_secret: str


def load_settings() -> Settings:
    """Read settings from the process environment.

    PODCAST_AUTH_MODE defaults to production, where a gateway secret of at least
    16 characters is mandatory: the service refuses to start otherwise (fail
    closed). Only an explicit PODCAST_AUTH_MODE=dev relaxes the signature check,
    for local integration work.
    """
    url = os.environ.get("PODCAST_DATABASE_URL", "").strip()
    schema = os.environ.get("PODCAST_DB_SCHEMA", "").strip() or DEFAULT_SCHEMA
    mode = os.environ.get("PODCAST_AUTH_MODE", "").strip().lower() or AUTH_MODE_PRODUCTION
    if mode not in AUTH_MODES:
        raise RuntimeError(
            f"PODCAST_AUTH_MODE must be one of {AUTH_MODES}, got {mode!r}"
        )
    secret = os.environ.get("PODCAST_GATEWAY_SECRET", "").strip()
    if mode == AUTH_MODE_PRODUCTION and len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(
            "PODCAST_GATEWAY_SECRET must be set to at least "
            f"{MIN_SECRET_LENGTH} characters when PODCAST_AUTH_MODE=production; "
            "the service refuses to start without it (fail closed)"
        )
    return Settings(
        database_url=url,
        db_schema=schema,
        auth_mode=mode,
        gateway_secret=secret,
    )