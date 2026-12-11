"""Shared ``Retry-After`` header parsing for HTTP clients."""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

MAX_RETRY_AFTER_SECONDS = 60.0


def parse_retry_after(value: str | None) -> float | None:
    """Parse Retry-After as integer seconds or HTTP-date; cap and ignore invalid."""
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        seconds = float(text)
        if seconds < 0:
            return None
        return min(seconds, MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    delay = (when.astimezone(UTC) - datetime.now(UTC)).total_seconds()
    if delay < 0:
        return 0.0
    return min(delay, MAX_RETRY_AFTER_SECONDS)
