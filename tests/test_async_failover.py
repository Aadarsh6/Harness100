
import asyncio

from unittest.mock import AsyncMock, Mock

import pytest

from gateway.base import ModelResponse
from gateway.errors import ProviderError
from gateway.async_gateway import AsyncLLMGateway

from gateway.async_failover import (
    AsyncSessionFailoverProvider
)


def create_response():

    return ModelResponse(
        content="Done",
        finish_reason="stop",
        tool_calls=[]
    )


def create_provider():

    provider = Mock()

    provider.complete = AsyncMock(
        return_value=create_response()
    )

    return provider


@pytest.mark.asyncio
async def test_primary_selection():

    primary = create_provider()
    backup = create_provider()

    failover = AsyncSessionFailoverProvider({
        "primary": primary,
        "backup": backup
    })

    result = await failover.complete([], [])

    assert result.content == "Done"

    assert failover.active_provider == "primary"

    backup.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_retryable_fallback():

    primary = create_provider()
    backup = create_provider()

    primary.complete.side_effect = ProviderError(
        "http_503",
        retryable=True
    )

    failover = AsyncSessionFailoverProvider({
        "primary": primary,
        "backup": backup
    })

    await failover.complete([], [])

    assert failover.active_provider == "backup"

    assert failover.fallback_count == 1

    backup.complete.assert_awaited_once()


@pytest.mark.asyncio
async def test_permanent_error():

    primary = create_provider()
    backup = create_provider()

    primary.complete.side_effect = ProviderError(
        "http_401",
        retryable=False
    )

    failover = AsyncSessionFailoverProvider({
        "primary": primary,
        "backup": backup
    })

    with pytest.raises(ProviderError) as caught:

        await failover.complete([], [])

    assert caught.value.code == "http_401"

    backup.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_token_budget_fallback():

    primary = create_provider()
    backup = create_provider()

    primary.complete.side_effect = ProviderError(
        "token_budget_exceeded",
        retryable=False
    )

    failover = AsyncSessionFailoverProvider({
        "primary": primary,
        "backup": backup
    })

    await failover.complete([], [])

    assert failover.active_provider == "backup"


@pytest.mark.asyncio
async def test_provider_affinity():

    primary = create_provider()
    backup = create_provider()

    primary.complete.side_effect = [
        ProviderError(
            "http_503",
            retryable=True
        ),
        create_response()
    ]

    failover = AsyncSessionFailoverProvider({
        "primary": primary,
        "backup": backup
    })

    await failover.complete([], [])

    await failover.complete([], [])

    assert failover.active_provider == "backup"

    assert primary.complete.await_count == 1

    assert backup.complete.await_count == 2


@pytest.mark.asyncio
async def test_no_mid_session_fallback():

    primary = create_provider()
    backup = create_provider()

    primary.complete.side_effect = [
        create_response(),
        ProviderError(
            "http_503",
            retryable=True
        )
    ]

    failover = AsyncSessionFailoverProvider({
        "primary": primary,
        "backup": backup
    })

    await failover.complete([], [])

    with pytest.raises(ProviderError):

        await failover.complete([], [])

    assert failover.active_provider == "primary"

    backup.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_all_providers_fail():

    primary = create_provider()
    backup = create_provider()

    primary.complete.side_effect = ProviderError(
        "http_503",
        retryable=True
    )

    backup.complete.side_effect = ProviderError(
        "http_429",
        retryable=True
    )

    failover = AsyncSessionFailoverProvider({
        "primary": primary,
        "backup": backup
    })

    with pytest.raises(ProviderError) as caught:

        await failover.complete([], [])

    assert caught.value.code == "http_429"

    assert failover.active_provider is None

    assert len(failover.selection_errors) == 2


@pytest.mark.asyncio
async def test_independent_concurrent_sessions():

    primary = create_provider()
    backup = create_provider()

    async def selective_failure(messages, tools):

        await asyncio.sleep(0)

        if messages[0]["content"] == "Session A":

            raise ProviderError(
                "http_503",
                retryable=True
            )

        return create_response()

    primary.complete.side_effect = selective_failure

    providers = {
        "primary": primary,
        "backup": backup
    }

    session_a = AsyncSessionFailoverProvider(
        providers
    )

    session_b = AsyncSessionFailoverProvider(
        providers
    )

    await asyncio.gather(

        session_a.complete(
            [{"role": "user", "content": "Session A"}],
            []
        ),

        session_b.complete(
            [{"role": "user", "content": "Session B"}],
            []
        )
    )

    assert session_a.active_provider == "backup"

    assert session_b.active_provider == "primary"

    assert session_a.fallback_count == 1

    assert session_b.fallback_count == 0


@pytest.mark.asyncio
async def test_existing_history_rejected():

    primary = create_provider()

    failover = AsyncSessionFailoverProvider({
        "primary": primary
    })

    messages = [
        {
            "role": "assistant",
            "content": "Previous response"
        }
    ]

    with pytest.raises(ProviderError) as caught:

        await failover.complete(messages, [])

    assert caught.value.code == (
        "unsafe_provider_selection"
    )

    primary.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_gateway_retry_before_fallback():

    primary = create_provider()
    backup = create_provider()

    primary.complete.side_effect = ProviderError(
        "http_503",
        retryable=True
    )

    primary_gateway = AsyncLLMGateway(
        provider=primary,
        max_attempts=3,
        sleep=AsyncMock()
    )

    backup_gateway = AsyncLLMGateway(
        provider=backup
    )

    failover = AsyncSessionFailoverProvider({
        "primary": primary_gateway,
        "backup": backup_gateway
    })

    result = await failover.complete([], [])

    assert result.content == "Done"

    assert primary.complete.await_count == 3

    assert backup.complete.await_count == 1

    assert failover.active_provider == "backup"

    assert failover.fallback_count == 1

    assert (
        primary_gateway.get_metrics()["retries"] == 2
    )
