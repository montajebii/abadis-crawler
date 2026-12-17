"""MED-11: Retry-After parsing, jitter bounds and the one in-call retry."""
import asyncio
import random
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from crawler.fetcher import Fetcher, parse_retry_after
from crawler.throttle import (
    MAX_RETRY_AFTER_SECONDS,
    AIMDConfig,
    AIMDController,
    jittered,
)
from crawler.useragent import UserAgentRotator

# ── parse_retry_after ────────────────────────────────────────


def test_parse_retry_after_seconds():
    assert parse_retry_after("120") == 120.0
    assert parse_retry_after(" 0 ") == 0.0


def test_parse_retry_after_missing_or_garbage():
    assert parse_retry_after(None) is None
    assert parse_retry_after("") is None
    assert parse_retry_after("   ") is None
    assert parse_retry_after("soon") is None


def test_parse_retry_after_http_date():
    now = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    header = format_datetime(now + timedelta(seconds=90), usegmt=True)
    assert parse_retry_after(header, now=now.timestamp()) == pytest.approx(90.0)


def test_parse_retry_after_past_http_date_is_zero():
    now = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    header = format_datetime(now - timedelta(seconds=90), usegmt=True)
    assert parse_retry_after(header, now=now.timestamp()) == 0.0


# ── jitter ──────────────────────────────────────────────────


def test_jittered_stays_within_bounds_and_varies():
    rng = random.Random(42)
    values = [jittered(100.0, rng=rng) for _ in range(200)]
    assert all(90.0 <= v <= 110.0 for v in values)
    assert len(set(values)) > 1


# ── AIMDController.on_rate_limited(retry_after=...) ─────────


def test_retry_after_never_shortens_own_backoff():
    c = AIMDController(AIMDConfig(backoff_schedule_seconds=[30]))
    assert c.on_rate_limited(retry_after=5) == 30.0


def test_retry_after_lengthens_backoff():
    c = AIMDController(AIMDConfig(backoff_schedule_seconds=[30]))
    assert c.on_rate_limited(retry_after=120) == 120.0


def test_retry_after_is_capped():
    c = AIMDController(AIMDConfig(backoff_schedule_seconds=[30]))
    assert c.on_rate_limited(retry_after=10**9) == MAX_RETRY_AFTER_SECONDS


# ── Fetcher: one in-call retry after the backoff ─────────────


class _Resp:
    def __init__(self, status, headers=None):
        self.status = status
        self.headers = headers or {}


class _Page:
    def __init__(self, responses):
        self.responses = list(responses)
        self.gotos = []
        self.closed = False

    async def goto(self, url, **kwargs):
        self.gotos.append(url)
        return self.responses.pop(0)

    async def content(self):
        return "<html>ok</html>"

    async def wait_for_selector(self, *args, **kwargs):
        return None

    async def close(self):
        self.closed = True


class _Context:
    def __init__(self, page):
        self.page = page

    async def new_page(self):
        return self.page


def _make_fetcher(responses, monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    throttle = AIMDController(AIMDConfig(initial_min_delay=0, initial_max_delay=0))
    fetcher = Fetcher(throttle, UserAgentRotator())
    page = _Page(responses)
    fetcher._context = _Context(page)
    return fetcher, page, sleeps


def test_fetch_honors_retry_after_and_retries_once(monkeypatch):
    fetcher, page, sleeps = _make_fetcher(
        [_Resp(429, {"retry-after": "120"}), _Resp(200)], monkeypatch
    )
    result = asyncio.run(fetcher.fetch("https://abadis.ir/dehkhoda/?ch=x"))
    assert result.status == 200
    assert result.html == "<html>ok</html>"
    assert len(page.gotos) == 2
    positive = [s for s in sleeps if s > 0]
    assert len(positive) == 1
    assert 108.0 <= positive[0] <= 132.0
    assert page.closed


def test_fetch_returns_error_after_second_429(monkeypatch):
    fetcher, page, _ = _make_fetcher([_Resp(429), _Resp(429)], monkeypatch)
    result = asyncio.run(fetcher.fetch("https://abadis.ir/dehkhoda/?ch=x"))
    assert result.status == 429
    assert result.html is None
    assert "after retry" in result.error
    assert len(page.gotos) == 2
