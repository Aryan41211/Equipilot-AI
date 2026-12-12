# EquiPilot AI — Resilience utility tests.
# Bounded retries, exponential backoff + jitter, circuit breaker, rate limiter.

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from backend.utils.resilience import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerOpenError,
    CircuitState,
    RateLimiter,
    RetryPolicy,
    RetryResult,
    bounded_retry,
)


class _Flaky:
    """Callable that fails N times then succeeds."""

    def __init__(self, fail_times: int, value: Any = "ok"):
        self.fail_times = fail_times
        self.value = value
        self.calls = 0

    async def __call__(self, *args, **kwargs):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("transient failure")
        return self.value


class _AlwaysFails:
    async def __call__(self, *args, **kwargs):
        raise ValueError("permanent failure")


async def test_bounded_retry_succeeds_after_retries():
    flaky = _Flaky(fail_times=2)
    policy = RetryPolicy(max_attempts=5, base_delay_seconds=0.0, jitter=False)
    result = await bounded_retry(flaky, policy=policy)

    assert result.succeeded is True
    assert result.value == "ok"
    assert result.attempts == 3


async def test_bounded_retry_exhausts_attempts():
    always = _AlwaysFails()
    policy = RetryPolicy(max_attempts=3, base_delay_seconds=0.0, jitter=False)
    result = await bounded_retry(always, policy=policy)

    assert result.succeeded is False
    assert result.attempts == 3
    assert isinstance(result.exception, ValueError)


async def test_bounded_retry_never_raises():
    always = _AlwaysFails()
    result = await bounded_retry(always)
    assert isinstance(result, RetryResult)
    assert result.succeeded is False


async def test_circuit_breaker_closes_and_trips():
    cb = CircuitBreaker(
        "test",
        config=CircuitBreakerConfig(
            failure_threshold=2,
            recovery_timeout_seconds=0.05,
            half_open_max_calls=1,
        ),
    )

    # Two failures trip the breaker.
    failing = _Flaky(fail_times=10)
    for _ in range(2):
        with pytest.raises(ConnectionError):
            await cb.call(failing)

    assert cb.state == CircuitState.OPEN
    assert cb.stats.failures == 2

    # While open, calls fail fast without invoking func.
    with pytest.raises(CircuitBreakerOpenError):
        await cb.call(failing)
    assert failing.calls == 2  # no additional calls while open


async def test_circuit_breaker_recovers_via_half_open():
    cb = CircuitBreaker(
        "recover",
        config=CircuitBreakerConfig(
            failure_threshold=1,
            recovery_timeout_seconds=0.05,
            half_open_max_calls=1,
        ),
    )

    failing = _Flaky(fail_times=10)
    with pytest.raises(ConnectionError):
        await cb.call(failing)
    assert cb.state == CircuitState.OPEN

    # Wait for recovery timeout.
    await asyncio.sleep(0.06)

    # Half-open trial succeeds -> back to closed.
    succeeding = _Flaky(fail_times=0)
    result = await cb.call(succeeding)
    assert result == "ok"
    assert cb.state == CircuitState.CLOSED


async def test_rate_limiter_allows_burst_then_waits():
    # 2 calls per 0.2s period; burst of 2 immediate, third must wait.
    limiter = RateLimiter(max_calls=2, period_seconds=0.2, max_wait_seconds=1.0)

    assert await limiter.acquire() is True
    assert await limiter.acquire() is True

    started = time.monotonic()
    ok = await limiter.acquire()
    elapsed = time.monotonic() - started
    assert ok is True
    assert elapsed >= 0.05  # had to wait for a token


async def test_rate_limiter_times_out():
    limiter = RateLimiter(max_calls=1, period_seconds=5.0, max_wait_seconds=0.05)

    assert await limiter.acquire() is True
    ok = await limiter.acquire()
    assert ok is False  # timeout before a token is available


async def test_retry_policy_delay_capped():
    policy = RetryPolicy(
        base_delay_seconds=1.0,
        max_delay_seconds=5.0,
        backoff_multiplier=10.0,
        jitter=False,
    )
    assert policy.delay_for(0) == 1.0
    assert policy.delay_for(1) == 5.0  # capped at max
    assert policy.delay_for(10) == 5.0


async def test_retry_policy_is_retryable():
    policy = RetryPolicy(retryable_exceptions=(ConnectionError, TimeoutError))
    assert policy.is_retryable(ConnectionError("x")) is True
    assert policy.is_retryable(ValueError("x")) is False
