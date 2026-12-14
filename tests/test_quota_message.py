"""
What the chat says when Gemini answers 429.

The app always said "wait a minute". When the daily free quota was used up,
the real wait was hours (the error asked for 17274 seconds), so the advice
was wrong. The 429 body says which quota was hit and how long to wait:
use both.
"""

from __future__ import annotations

from datetime import datetime

from google.genai import errors

import app

_NOW = datetime(2026, 12, 14, 14, 12, tzinfo=app._VENUE_TZ)


def _quota_error(quota_id: str | None, retry_delay: str | None) -> errors.ClientError:
    details: list[dict] = []
    if quota_id:
        details.append({
            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
            "violations": [{"quotaId": quota_id, "quotaValue": "500"}],
        })
    if retry_delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay})
    body = {"error": {"code": 429, "message": "You exceeded your current quota", "status": "RESOURCE_EXHAUSTED", "details": details}}
    return errors.ClientError(429, body)


def test_daily_quota_says_daily_and_when_it_resets() -> None:
    exc = _quota_error("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "17274s")

    text = app._friendly_api_error(exc, now=_NOW)

    assert "daily" in text
    assert "19:00" in text  # 14:12 plus 17274 s is 18:59:54, shown rounded up
    assert "minute" not in text


def test_daily_quota_without_a_delay_still_says_daily() -> None:
    exc = _quota_error("GenerateRequestsPerDayPerProjectPerModel-FreeTier", None)

    text = app._friendly_api_error(exc, now=_NOW)

    assert "daily" in text
    assert "minute" not in text


def test_per_minute_quota_gives_the_wait_in_seconds() -> None:
    exc = _quota_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "38s")

    text = app._friendly_api_error(exc, now=_NOW)

    assert "38 seconds" in text
    assert "daily" not in text


def test_429_without_details_keeps_the_short_wait_advice() -> None:
    exc = errors.ClientError(429, {"error": {"code": 429, "message": "Too many requests"}})

    text = app._friendly_api_error(exc, now=_NOW)

    assert "rate-limited" in text
    assert "daily" not in text


def test_other_errors_are_unchanged() -> None:
    exc = errors.ClientError(403, {"error": {"code": 403, "message": "bad key"}})

    assert "GOOGLE_API_KEY" in app._friendly_api_error(exc, now=_NOW)
