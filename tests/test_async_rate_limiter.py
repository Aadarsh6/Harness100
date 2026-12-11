
import asyncio

import pytest

from gateway.errors import ProviderError

from gateway.async_rate_limiter import (
    AsyncSlidingWindowRateLimiter
)


# ==========================================
# Fake asynchronous clock
# ==========================================

class FakeAsyncClock:

    def __init__(self):

        self.now = 0.0
        self.sleeps = []

    def monotonic(self):

        return self.now

    async def sleep(self, seconds):

        self.sleeps.append(seconds)

        self.now += seconds

        await asyncio.sleep(0)

    def advance(self, seconds):

        self.now += seconds


def create_limiter(
    max_requests=2,
    max_tokens=None
):

    clock = FakeAsyncClock()

    limiter = AsyncSlidingWindowRateLimiter(
        max_requests=max_requests,
        max_tokens=max_tokens,
        window_seconds=10,
        clock=clock.monotonic,
        sleep=clock.sleep
    )

    return limiter, clock


# ==========================================
# Request quota tests
# ==========================================

@pytest.mark.asyncio
async def test_async_requests_within_limit():

    limiter, clock = create_limiter()

    await limiter.acquire()
    await limiter.acquire()

    state = await limiter.snapshot()

    assert state["requests_in_window"] == 2

    assert clock.sleeps == []


@pytest.mark.asyncio
async def test_async_request_wait():

    limiter, clock = create_limiter()

    await limiter.acquire()
    await limiter.acquire()

    await limiter.acquire()

    state = await limiter.snapshot()

    assert clock.now == 10

    assert clock.sleeps == [10]

    assert state["timestamps"] == [10]


@pytest.mark.asyncio
async def test_async_sliding_expiration():

    limiter, clock = create_limiter()

    await limiter.acquire()

    clock.advance(4)

    await limiter.acquire()

    clock.advance(2)

    await limiter.acquire()

    state = await limiter.snapshot()

    assert clock.now == 10

    assert clock.sleeps == [4]

    assert state["timestamps"] == [4, 10]


# ==========================================
# Token quota tests
# ==========================================

@pytest.mark.asyncio
async def test_async_token_budget_wait():

    limiter, clock = create_limiter(
        max_requests=10,
        max_tokens=100
    )

    await limiter.acquire(estimated_tokens=60)

    await limiter.acquire(estimated_tokens=40)

    await limiter.acquire(estimated_tokens=30)

    state = await limiter.snapshot()

    assert clock.now == 10

    assert state["tokens_in_window"] == 30


@pytest.mark.asyncio
async def test_async_oversized_token_request():

    limiter, clock = create_limiter(
        max_tokens=100
    )

    with pytest.raises(ProviderError) as caught:

        await limiter.acquire(
            estimated_tokens=101
        )

    assert caught.value.code == (
        "token_budget_exceeded"
    )

    assert caught.value.retryable is False

    state = await limiter.snapshot()

    assert state["requests_in_window"] == 0


# ==========================================
# Reconciliation tests
# ==========================================

@pytest.mark.asyncio
async def test_async_reconciliation():

    limiter, clock = create_limiter(
        max_tokens=100
    )

    reservation = await limiter.acquire(
        estimated_tokens=80
    )

    result = await limiter.reconcile(
        reservation,
        actual_tokens=50
    )

    assert result is True

    state = await limiter.snapshot()

    assert state["tokens_in_window"] == 50


@pytest.mark.asyncio
async def test_async_duplicate_reconciliation():

    limiter, clock = create_limiter(
        max_tokens=100
    )

    reservation = await limiter.acquire(
        estimated_tokens=80
    )

    assert await limiter.reconcile(
        reservation, 50
    ) is True

    assert await limiter.reconcile(
        reservation, 20
    ) is False

    state = await limiter.snapshot()

    assert state["tokens_in_window"] == 50


@pytest.mark.asyncio
async def test_async_expired_reconciliation():

    limiter, clock = create_limiter(
        max_tokens=100
    )

    reservation = await limiter.acquire(
        estimated_tokens=80
    )

    clock.advance(10)

    assert await limiter.reconcile(
        reservation, 50
    ) is False

    state = await limiter.snapshot()

    assert state["tokens_in_window"] == 0


# ==========================================
# Concurrent admission test
# ==========================================

@pytest.mark.asyncio
async def test_concurrent_admission():

    clock = FakeAsyncClock()

    waiting = asyncio.Event()
    release = asyncio.Event()

    async def controlled_sleep(seconds):

        waiting.set()

        await release.wait()

    limiter = AsyncSlidingWindowRateLimiter(
        max_requests=2,
        window_seconds=10,
        clock=clock.monotonic,
        sleep=controlled_sleep
    )

    tasks = [
        asyncio.create_task(limiter.acquire())
        for _ in range(3)
    ]

    try:

        await asyncio.wait_for(
            waiting.wait(),
            timeout=1
        )

        state = await asyncio.wait_for(
            limiter.snapshot(),
            timeout=1
        )

        assert state["requests_in_window"] == 2

        assert sum(
            task.done() for task in tasks
        ) == 2

        clock.advance(10)

        release.set()

        results = await asyncio.wait_for(
            asyncio.gather(*tasks),
            timeout=1
        )

        assert len(results) == 3

        state = await limiter.snapshot()

        assert state["requests_in_window"] == 1

    finally:

        for task in tasks:
            if not task.done():
                task.cancel()

        await asyncio.gather(
            *tasks,
            return_exceptions=True
        )


# ==========================================
# Cancellation safety test
# ==========================================

@pytest.mark.asyncio
async def test_cancelled_wait_does_not_reserve():

    clock = FakeAsyncClock()

    waiting = asyncio.Event()

    never_release = asyncio.Event()

    async def controlled_sleep(seconds):

        waiting.set()

        await never_release.wait()

    limiter = AsyncSlidingWindowRateLimiter(
        max_requests=1,
        max_tokens=100,
        window_seconds=10,
        clock=clock.monotonic,
        sleep=controlled_sleep
    )

    await limiter.acquire(
        estimated_tokens=60
    )

    task = asyncio.create_task(
        limiter.acquire(estimated_tokens=20)
    )

    try:

        await asyncio.wait_for(
            waiting.wait(),
            timeout=1
        )

        task.cancel()

        with pytest.raises(asyncio.CancelledError):

            await task

        state = await limiter.snapshot()

        assert state["requests_in_window"] == 1

        assert state["tokens_in_window"] == 60

    finally:

        if not task.done():
            task.cancel()

        await asyncio.gather(
            task,
            return_exceptions=True
        )
