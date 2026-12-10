
from unittest.mock import Mock, patch

import pytest

from gateway.rate_limiter import (
    SlidingWindowRateLimiter
)

from gateway.base import ModelResponse, TokenUsage
from gateway.errors import ProviderError
from gateway.gateway import LLMGateway
from gateway.rate_limiter import estimate_request_tokens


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


# ======================================================
# Token Limiter
# ======================================================


def create_token_limiter():

    clock = FakeClock()

    limiter = SlidingWindowRateLimiter(
        max_requests=10,
        max_tokens=100,
        window_seconds=10,
        clock=clock.monotonic,
        sleep=clock.sleep
    )

    return limiter, clock


def test_reconciliation_releases_tokens():

    limiter, clock = create_token_limiter()

    reservation = limiter.acquire(
        estimated_tokens=80
    )

    assert limiter.tokens_in_window == 80

    assert limiter.reconcile(
        reservation,
        actual_tokens=50
    ) is True

    assert limiter.tokens_in_window == 50

    limiter.acquire(estimated_tokens=50)

    assert limiter.tokens_in_window == 100
    assert clock.sleeps == []


def test_reconciliation_accounts_for_overage():

    limiter, clock = create_token_limiter()

    reservation = limiter.acquire(
        estimated_tokens=80
    )

    limiter.reconcile(
        reservation,
        actual_tokens=120
    )

    assert limiter.tokens_in_window == 120

    limiter.acquire(estimated_tokens=10)

    assert clock.now == 10
    assert clock.sleeps == [10]
    assert limiter.tokens_in_window == 10


def test_expired_reservation_reconciliation():

    limiter, clock = create_token_limiter()

    reservation = limiter.acquire(
        estimated_tokens=80
    )

    clock.advance(10)

    result = limiter.reconcile(
        reservation,
        actual_tokens=50
    )

    assert result is False
    assert limiter.tokens_in_window == 0


def test_duplicate_and_foreign_reconciliation():

    limiter, clock = create_token_limiter()

    other_limiter, _ = create_token_limiter()

    reservation = limiter.acquire(
        estimated_tokens=80
    )

    foreign = other_limiter.acquire(
        estimated_tokens=80
    )

    assert limiter.reconcile(foreign, 50) is False

    assert limiter.tokens_in_window == 80

    assert limiter.reconcile(reservation, 50) is True

    assert limiter.reconcile(reservation, 20) is False

    assert limiter.tokens_in_window == 50


@pytest.mark.parametrize(
    "enabled, usage, expected",
    [
        (
            True,
            TokenUsage(30, 20, 50),
            50
        ),
        (
            False,
            TokenUsage(30, 20, 50),
            80
        ),
        (
            True,
            None,
            80
        )
    ]
)
def test_gateway_reconciliation(
    enabled,
    usage,
    expected
):

    limiter, clock = create_token_limiter()

    provider = Mock()

    provider.complete.return_value = ModelResponse(
        content="Done",
        finish_reason="stop",
        tool_calls=[],
        usage=usage
    )

    gateway = LLMGateway(
        provider=provider,
        rate_limiter=limiter,
        token_estimator=lambda messages, tools: 80,
        reconcile_usage=enabled
    )

    result = gateway.complete([], [])

    assert result.content == "Done"

    assert limiter.tokens_in_window == expected


def test_failed_request_retains_reservation():

    limiter, clock = create_token_limiter()

    provider = Mock()

    provider.complete.side_effect = ProviderError(
        "connection_error",
        retryable=True
    )

    gateway = LLMGateway(
        provider=provider,
        max_attempts=1,
        rate_limiter=limiter,
        token_estimator=lambda messages, tools: 80,
        reconcile_usage=True
    )

    with pytest.raises(ProviderError):

        gateway.complete([], [])

    assert limiter.tokens_in_window == 80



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


def test_token_budget_wait():

    clock = FakeClock()

    limiter = SlidingWindowRateLimiter(
        max_requests=10,
        max_tokens=100,
        window_seconds=10,
        clock=clock.monotonic,
        sleep=clock.sleep
    )

    limiter.acquire(estimated_tokens=60)
    limiter.acquire(estimated_tokens=40)

    assert clock.now == 0
    assert limiter.tokens_in_window == 100

    limiter.acquire(estimated_tokens=30)

    assert clock.now == 10
    assert clock.sleeps == [10]
    assert limiter.tokens_in_window == 30


def test_both_quotas_enforced():

    clock = FakeClock()

    limiter = SlidingWindowRateLimiter(
        max_requests=2,
        max_tokens=1000,
        window_seconds=10,
        clock=clock.monotonic,
        sleep=clock.sleep
    )

    limiter.acquire(estimated_tokens=10)
    limiter.acquire(estimated_tokens=10)

    limiter.acquire(estimated_tokens=10)

    # Request quota exhausted despite
    # sufficient token capacity.

    assert clock.now == 10
    assert limiter.tokens_in_window == 10


def test_oversized_token_request():

    clock = FakeClock()

    limiter = SlidingWindowRateLimiter(
        max_requests=10,
        max_tokens=100,
        clock=clock.monotonic,
        sleep=clock.sleep
    )

    with pytest.raises(ProviderError) as caught:

        limiter.acquire(estimated_tokens=101)

    assert caught.value.code == "token_budget_exceeded"
    assert caught.value.retryable is False

    assert clock.sleeps == []
    assert len(limiter.timestamps) == 0


def test_missing_token_estimate():

    limiter = SlidingWindowRateLimiter(
        max_requests=10,
        max_tokens=100
    )

    with pytest.raises(ValueError):

        limiter.acquire()


def test_token_estimation():

    short_message = [
        {"role": "user", "content": "Hello"}
    ]

    long_message = [
        {"role": "user", "content": "Hello " * 100}
    ]

    short_cost = estimate_request_tokens(
        short_message, []
    )

    long_cost = estimate_request_tokens(
        long_message, []
    )

    assert short_cost > 512
    assert long_cost > short_cost


def test_gateway_token_budget_and_wait_metrics():

    clock = FakeClock()

    limiter = SlidingWindowRateLimiter(
        max_requests=10,
        max_tokens=100,
        window_seconds=10,
        clock=clock.monotonic,
        sleep=clock.sleep
    )

    provider = Mock()

    provider.complete.return_value = ModelResponse(
        content="Done",
        finish_reason="stop",
        tool_calls=[]
    )

    gateway = LLMGateway(
        provider=provider,
        rate_limiter=limiter,
        token_estimator=lambda messages, tools: 60
    )

    with patch(
        "gateway.gateway.time.perf_counter",
        side_effect=clock.monotonic
    ):

        gateway.complete([], [])
        gateway.complete([], [])

    metrics = gateway.get_metrics()

    assert provider.complete.call_count == 2

    assert clock.now == 10

    assert metrics["rate_limit_wait_ms"] == 10000

    assert metrics["total_latency_ms"] == 0

    assert metrics["successful_attempts"] == 2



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
