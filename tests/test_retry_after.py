"""Retry-After parsing: only finite, non-negative values are honoured; the rest fall back."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest

from equitytrace.retry_after import MAX_RETRY_AFTER_SECONDS, parse_retry_after


@pytest.mark.parametrize(
    "value",
    [None, "", "   ", "soon", "nan", "NaN", "inf", "-inf", "Infinity", "1e999", "-1", "-0.5"],
)
def test_invalid_values_are_ignored(value: str | None) -> None:
    assert parse_retry_after(value) is None


@pytest.mark.parametrize(
    ("value", "expected"), [("0", 0.0), ("3", 3.0), (" 12 ", 12.0), ("2.5", 2.5)]
)
def test_finite_seconds_are_honoured(value: str, expected: float) -> None:
    assert parse_retry_after(value) == expected


def test_large_seconds_are_capped() -> None:
    assert parse_retry_after("99999") == MAX_RETRY_AFTER_SECONDS


def test_http_date_in_the_past_is_zero_and_future_is_capped() -> None:
    past = datetime.now(UTC) - timedelta(hours=1)
    future = datetime.now(UTC) + timedelta(hours=1)
    assert parse_retry_after(format_datetime(past, usegmt=True)) == 0.0
    assert parse_retry_after(format_datetime(future, usegmt=True)) == MAX_RETRY_AFTER_SECONDS
    assert parse_retry_after("Mon, 01 Jan 99999 00:00:00 GMT") is None
