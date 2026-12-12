# EquiPilot AI - Resilience Utilities
# Bounded retries, exponential backoff with jitter, circuit breaker, and
# rate-limit handling for external data sources (yfinance, news APIs, LLM).

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Callable
from contextlib import nullcontext  # noqa: F401  (re-exported for consumers)
from dataclasses import dataclass
from enum import Enum
from typing import Any, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class CircuitState(str, Enum):
    CLOSED = "closed"  # requests pass through
    OPEN = "open"  # requests fail fast (recent failures)
    HALF_OPEN = "half_open"  # trial request to test recovery


@dataclass
class RetryPolicy:
    """Policy governing bounded retries for an external call."""

    max_attempts: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    backoff_multiplier: float = 2.0
    jitter: bool = True
    jitter_seconds: float = 0.5
    retryable_exceptions: tuple[type[Exception], ...] = (Exception,)

    def delay_for(self, attempt: int) -> float:
        """Exponential backoff delay (with optional jitter) for a given attempt."""
        delay = min(
            self.base_delay_seconds * (self.backoff_multiplier**attempt),
            self.max_delay_seconds,
        )
        if self.jitter:
            delay = delay + random.uniform(0.0, self.jitter_seconds)
        return delay

    def is_retryable(self, exc: BaseException) -> bool:
        return isinstance(exc, self.retryable_exceptions)


@dataclass
class CircuitBreakerConfig:
    failure_threshold: int = 5
    recovery_timeout_seconds: float = 30.0
    half_open_max_calls: int = 3


@dataclass
class CircuitBreakerStats:
    failures: int = 0
    successes: int = 0
    total_calls: int = 0
    state_changes: int = 0
    last_failure_time: float | None = None
    last_success_time: float | None = None


class CircuitBreaker:
    """Circuit breaker that trips after repeated failures and recovers slowly.

    States:
    - CLOSED: calls pass through; failures count toward threshold.
    - OPEN: calls fail fast without invoking the function.
    - HALF_OPEN: a limited number of trial calls are allowed to test recovery.
    """

    def __init__(self, name: str, config: CircuitBreakerConfig | None = None):
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self._state = CircuitState.CLOSED
        self._stats = CircuitBreakerStats()
        self._state_entered_at = time.time()
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        return self._state

    @property
    def stats(self) -> CircuitBreakerStats:
        return self._stats

    def _transition(self, new_state: CircuitState) -> None:
        if self._state != new_state:
            old = self._state
            self._state = new_state
            self._state_entered_at = time.time()
            self._stats.state_changes += 1
            logger.info(
                "circuit_breaker.transition breaker=%s from=%s to=%s",
                self.name,
                old.value,
                new_state.value,
            )

    def _should_attempt_reset(self) -> bool:
        return (time.time() - self._state_entered_at) >= self.config.recovery_timeout_seconds

    async def call(self, func: Callable[..., Any], *args, **kwargs) -> Any:
        """Invoke ``func`` with circuit-breaker protection."""
        async with self._lock:
            if self._state == CircuitState.OPEN:
                if self._should_attempt_reset():
                    self._transition(CircuitState.HALF_OPEN)
                else:
                    self._stats.total_calls += 1
                    raise CircuitBreakerOpenError(
                        f"Circuit breaker '{self.name}' is OPEN (fail fast)"
                    )
            self._stats.total_calls += 1

        try:
            result = await func(*args, **kwargs)
        except Exception:
            async with self._lock:
                self._stats.failures += 1
                self._stats.last_failure_time = time.time()
                if self._state == CircuitState.HALF_OPEN or (
                    self._state == CircuitState.CLOSED
                    and self._stats.failures >= self.config.failure_threshold
                ):
                    self._transition(CircuitState.OPEN)
            raise
        else:
            async with self._lock:
                self._stats.successes += 1
                self._stats.last_success_time = time.time()
                if (
                    self._state == CircuitState.HALF_OPEN
                    and self._stats.successes >= self.config.half_open_max_calls
                ):
                    self._transition(CircuitState.CLOSED)
                    self._stats.failures = 0
            return result


class CircuitBreakerOpenError(Exception):
    """Raised when a circuit breaker is OPEN and the call is rejected."""


@dataclass
class RetryResult:
    """Outcome of a bounded-retry invocation."""

    value: Any = None
    exception: BaseException | None = None
    attempts: int = 0
    total_delay_seconds: float = 0.0
    succeeded: bool = False


async def bounded_retry(
    func: Callable[..., Any],
    *args,
    policy: RetryPolicy | None = None,
    **kwargs,
) -> RetryResult:
    """Invoke ``func`` with bounded retries and exponential backoff.

    Returns a ``RetryResult`` describing success/failure, attempts used, and
    total delay. Never raises — callers inspect ``succeeded`` / ``exception``.

    Args:
        func: Async callable to invoke.
        policy: Retry policy (defaults to 3 attempts, 1s base delay).
    """
    policy = policy or RetryPolicy()
    result = RetryResult()
    last_exc: BaseException | None = None

    for attempt in range(policy.max_attempts):
        result.attempts = attempt + 1
        try:
            value = await func(*args, **kwargs)
            result.value = value
            result.succeeded = True
            return result
        except Exception as exc:  # capture every outcome in RetryResult
            last_exc = exc
            result.exception = exc
            # Last attempt: do not sleep.
            if attempt + 1 >= policy.max_attempts:
                break
            # Only retry retryable failures; non-retryable ones break out.
            if not policy.is_retryable(exc):
                break
            delay = policy.delay_for(attempt)
            result.total_delay_seconds += delay
            logger.warning(
                "resilience.retry attempt=%s/%s delay=%.3fs error=%s",
                attempt + 1,
                policy.max_attempts,
                delay,
                str(exc),
            )
            await asyncio.sleep(delay)

    result.succeeded = False
    result.exception = last_exc
    return result


class RateLimiter:
    """Token-bucket rate limiter for external API calls.

    Allows up to ``max_calls`` per ``period_seconds``. ``acquire`` waits until
    a token is available, respecting ``max_wait_seconds`` before giving up.
    """

    def __init__(
        self,
        *,
        max_calls: int,
        period_seconds: float,
        max_wait_seconds: float = 60.0,
    ):
        self.max_calls = int(max_calls)
        self.period_seconds = float(period_seconds)
        self.max_wait_seconds = float(max_wait_seconds)
        self._tokens = float(max_calls)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> bool:
        """Wait for a token to become available. Returns False on timeout."""
        deadline = time.monotonic() + self.max_wait_seconds
        while True:
            async with self._lock:
                self._refill()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return True
                wait = self.period_seconds / self.max_calls
            now = time.monotonic()
            if now >= deadline:
                return False
            sleep_for = min(wait, deadline - now, 0.2)
            await asyncio.sleep(sleep_for)

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        if elapsed > 0:
            self._tokens = min(
                float(self.max_calls),
                self._tokens + elapsed * (self.max_calls / self.period_seconds),
            )
            self._last_refill = now

    @property
    def available(self) -> float:
        """Best-effort snapshot of currently available tokens (not synchronized)."""
        self._refill()
        return self._tokens
