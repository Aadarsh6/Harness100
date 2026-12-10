
from unittest.mock import Mock, patch

import pytest

from gateway.rate_limiter import (
    SlidingWindowRateLimiter
)

from gateway.base import ModelResponse
from gateway.errors import ProviderError
from gateway.gateway import LLMGateway


# ==========================================
#           Simulated clock
# ==========================================

class FakeClock:  #Instead of actually waiting ten seconds, we simulate the passage of time.  The limiter believes ten seconds have passed, while our test finishes almost instantly.

    def __init__(self):

        self.now = 0.0
        self.sleeps = []

    def monotonic(self):

        return self.now

    def sleep(self, seconds):

        self.sleeps.append(seconds)
        self.now += seconds

    def advance(self, seconds):

        self.now += seconds


def create_limiter(max_requests=2, window_seconds=10):

    clock = FakeClock()

    limiter = SlidingWindowRateLimiter(
        max_requests=max_requests,
        window_seconds=window_seconds,
        clock=clock.monotonic,
        sleep=clock.sleep
    )

    return limiter, clock


# ==========================================
# Rate limiter tests
# ==========================================

def test_requests_within_limit():

    limiter, clock = create_limiter()

    limiter.acquire()
    limiter.acquire()

    assert clock.now == 0
    assert clock.sleeps == []
    assert len(limiter.timestamps) == 2


def test_wait_when_limit_reached():

    limiter, clock = create_limiter()

    limiter.acquire()
    limiter.acquire()

    limiter.acquire()

    assert clock.now == 10
    assert clock.sleeps == [10]
    assert list(limiter.timestamps) == [10]


def test_sliding_window_expiration():

    limiter, clock = create_limiter()

    limiter.acquire()

    clock.advance(4)

    limiter.acquire()

    clock.advance(2)

    limiter.acquire()

    assert clock.now == 10
    assert clock.sleeps == [4]

    assert list(limiter.timestamps) == [4, 10]


def test_independent_rate_limiters():

    first, first_clock = create_limiter(
        max_requests=1
    )

    second, second_clock = create_limiter(
        max_requests=1
    )

    first.acquire()
    second.acquire()

    assert first_clock.sleeps == []
    assert second_clock.sleeps == []


def test_invalid_limit():

    with pytest.raises(ValueError):

        SlidingWindowRateLimiter(
            max_requests=0
        )


# ==========================================
# Gateway integration test
# ==========================================

@patch("gateway.gateway.time.sleep")
def test_every_retry_acquires_slot(mock_sleep):

    limiter = Mock()

    provider = Mock()

    provider.complete.side_effect = [
        ProviderError(
            "server_error",
            retryable=True
        ),
        ModelResponse(
            content="Done",
            finish_reason="stop",
            tool_calls=[]
        )
    ]

    gateway = LLMGateway(
        provider=provider,
        rate_limiter=limiter,
        max_attempts=3
    )

    result = gateway.complete([], [])

    assert result.content == "Done"

    assert limiter.acquire.call_count == 2

    assert provider.complete.call_count == 2
