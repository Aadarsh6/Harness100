
import asyncio

from unittest.mock import AsyncMock, Mock

import pytest

from gateway.base import ModelResponse, TokenUsage
from gateway.errors import ProviderError
from gateway.async_gateway import AsyncLLMGateway

from gateway.async_rate_limiter import (
    AsyncSlidingWindowRateLimiter
)


def create_response():

    return ModelResponse(
        content="Done",
        finish_reason="stop",
        tool_calls=[],
        usage=TokenUsage(30, 20, 50)
    )


def create_provider():

    provider = Mock()

    provider.complete = AsyncMock(
        return_value=create_response()
    )

    return provider


# ==========================================
# Successful response and metrics
# ==========================================

@pytest.mark.asyncio
async def test_async_gateway_success():

    provider = create_provider()

    gateway = AsyncLLMGateway(provider)

    result = await gateway.complete([], [])

    metrics = gateway.get_metrics()

    assert result.content == "Done"

    assert metrics["total_attempts"] == 1
    assert metrics["successful_attempts"] == 1
    assert metrics["failed_attempts"] == 0
    assert metrics["total_tokens"] == 50

    provider.complete.assert_awaited_once()


# ==========================================
# Retry behaviour
# ==========================================

@pytest.mark.asyncio
async def test_async_retry_then_success():

    provider = create_provider()

    provider.complete.side_effect = [
        ProviderError(
            "http_503",
            retryable=True
        ),
        create_response()
    ]

    sleep = AsyncMock()

    gateway = AsyncLLMGateway(
        provider,
        sleep=sleep
    )

    result = await gateway.complete([], [])

    assert result.content == "Done"

    metrics = gateway.get_metrics()

    assert metrics["total_attempts"] == 2
    assert metrics["failed_attempts"] == 1
    assert metrics["successful_attempts"] == 1
    assert metrics["retries"] == 1

    sleep.assert_awaited_once_with(1)


@pytest.mark.asyncio
async def test_async_retry_limit():

    provider = create_provider()

    provider.complete.side_effect = ProviderError(
        "http_503",
        retryable=True
    )

    sleep = AsyncMock()

    gateway = AsyncLLMGateway(
        provider,
        max_attempts=3,
        sleep=sleep
    )

    with pytest.raises(ProviderError):

        await gateway.complete([], [])

    assert provider.complete.await_count == 3

    assert sleep.await_count == 2

    assert [
        call.args[0]
        for call in sleep.await_args_list
    ] == [1, 2]


@pytest.mark.asyncio
async def test_async_permanent_error():

    provider = create_provider()

    provider.complete.side_effect = ProviderError(
        "http_401",
        retryable=False
    )

    sleep = AsyncMock()

    gateway = AsyncLLMGateway(
        provider,
        sleep=sleep
    )

    with pytest.raises(ProviderError):

        await gateway.complete([], [])

    provider.complete.assert_awaited_once()

    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_retry_after():

    provider = create_provider()

    provider.complete.side_effect = [
        ProviderError(
            "http_429",
            retryable=True,
            retry_after=5
        ),
        create_response()
    ]

    sleep = AsyncMock()

    gateway = AsyncLLMGateway(
        provider,
        sleep=sleep
    )

    await gateway.complete([], [])

    sleep.assert_awaited_once_with(5)


# ==========================================
# Quota integration
# ==========================================

@pytest.mark.asyncio
async def test_async_every_retry_acquires_quota():

    provider = create_provider()

    provider.complete.side_effect = [
        ProviderError(
            "http_503",
            retryable=True
        ),
        create_response()
    ]

    limiter = Mock()

    limiter.acquire = AsyncMock()

    gateway = AsyncLLMGateway(
        provider,
        rate_limiter=limiter,
        sleep=AsyncMock()
    )

    await gateway.complete([], [])

    assert limiter.acquire.await_count == 2


@pytest.mark.asyncio
async def test_async_gateway_reconciliation():

    provider = create_provider()

    limiter = AsyncSlidingWindowRateLimiter(
        max_requests=10,
        max_tokens=100,
        window_seconds=60
    )

    gateway = AsyncLLMGateway(
        provider,
        rate_limiter=limiter,
        token_estimator=lambda messages, tools: 80,
        reconcile_usage=True
    )

    await gateway.complete([], [])

    state = await limiter.snapshot()

    assert state["tokens_in_window"] == 50
    assert state["requests_in_window"] == 1


# ==========================================
# Bounded concurrency
# ==========================================

@pytest.mark.asyncio
async def test_async_gateway_concurrency_limit():

    active = 0
    peak = 0

    ready = asyncio.Event()
    release = asyncio.Event()

    async def slow_provider(messages, tools):

        nonlocal active, peak

        active += 1

        peak = max(peak, active)

        if active == 2:
            ready.set()

        try:

            await release.wait()

            return create_response()

        finally:

            active -= 1

    provider = Mock()

    provider.complete = AsyncMock(
        side_effect=slow_provider
    )

    gateway = AsyncLLMGateway(
        provider,
        max_concurrency=2
    )

    tasks = [
        asyncio.create_task(
            gateway.complete([], [])
        )
        for _ in range(5)
    ]

    try:

        await asyncio.wait_for(
            ready.wait(),
            timeout=1
        )

        assert active == 2

        assert provider.complete.await_count == 2

        release.set()

        results = await asyncio.wait_for(
            asyncio.gather(*tasks),
            timeout=1
        )

        assert len(results) == 5

        assert peak == 2

        assert (
            gateway.get_metrics()["successful_attempts"]
            == 5
        )

    finally:

        for task in tasks:
            if not task.done():
                task.cancel()

        await asyncio.gather(
            *tasks,
            return_exceptions=True
        )


# ==========================================
# Backoff releases semaphore
# ==========================================

@pytest.mark.asyncio
async def test_backoff_releases_semaphore():

    provider = create_provider()

    provider.complete.side_effect = [
        ProviderError(
            "http_503",
            retryable=True
        ),
        create_response(),
        create_response()
    ]

    waiting = asyncio.Event()
    release = asyncio.Event()

    async def controlled_sleep(seconds):

        waiting.set()

        await release.wait()

    gateway = AsyncLLMGateway(
        provider,
        max_concurrency=1,
        sleep=controlled_sleep
    )

    first = asyncio.create_task(
        gateway.complete([], [])
    )

    try:

        await asyncio.wait_for(
            waiting.wait(),
            timeout=1
        )

        # Second request must succeed while
        # the first request is in backoff.

        second = await asyncio.wait_for(
            gateway.complete([], []),
            timeout=1
        )

        assert second.content == "Done"

        assert not first.done()

        release.set()

        result = await asyncio.wait_for(
            first,
            timeout=1
        )

        assert result.content == "Done"

    finally:

        if not first.done():
            first.cancel()

        await asyncio.gather(
            first,
            return_exceptions=True
        )


# ==========================================
# Cancellation safety
# ==========================================

@pytest.mark.asyncio
async def test_cancellation_releases_permit():

    started = asyncio.Event()

    async def blocked_provider(messages, tools):

        started.set()

        await asyncio.Event().wait()

    provider = Mock()

    provider.complete = AsyncMock(
        side_effect=blocked_provider
    )

    gateway = AsyncLLMGateway(
        provider,
        max_concurrency=1
    )

    task = asyncio.create_task(
        gateway.complete([], [])
    )

    try:

        await asyncio.wait_for(
            started.wait(),
            timeout=1
        )

        task.cancel()

        with pytest.raises(asyncio.CancelledError):

            await task

        provider.complete.side_effect = None
        provider.complete.return_value = create_response()

        result = await asyncio.wait_for(
            gateway.complete([], []),
            timeout=1
        )

        assert result.content == "Done"

        metrics = gateway.get_metrics()

        assert metrics["total_attempts"] == 2
        assert metrics["successful_attempts"] == 1
        assert metrics["failed_attempts"] == 1
        assert metrics["retries"] == 0

    finally:

        if not task.done():
            task.cancel()

        await asyncio.gather(
            task,
            return_exceptions=True
        )
