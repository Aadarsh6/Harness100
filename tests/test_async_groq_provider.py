
import pytest
import groq
import httpx

from unittest.mock import Mock, AsyncMock

from gateway.errors import ProviderError

from gateway.providers.async_groq_provider import (
    AsyncGroqProvider
)


def create_provider():

    client = Mock()

    client.chat.completions.create = AsyncMock()

    provider = AsyncGroqProvider(
        client=client,
        model="mock-model"
    )

    return provider, client


@pytest.mark.asyncio
async def test_async_groq_text_response():

    provider, client = create_provider()

    message = Mock(
        content="Done",
        tool_calls=None
    )

    message.model_dump.return_value = {
        "role": "assistant",
        "content": "Done"
    }

    client.chat.completions.create.return_value = Mock(
        choices=[
            Mock(
                message=message,
                finish_reason="stop"
            )
        ],
        usage=Mock(
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15
        )
    )

    result = await provider.complete([], [])

    assert result.content == "Done"

    assert result.finish_reason == "stop"

    assert result.tool_calls == []

    assert result.usage.total_tokens == 15

    client.chat.completions.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_async_groq_tool_call():

    provider, client = create_provider()

    tool_call = Mock()

    tool_call.id = "call_1"

    tool_call.function.name = "get_order"

    tool_call.function.arguments = (
        '{"order_id":"501"}'
    )

    tool_call.model_dump.return_value = {
        "id": "call_1",
        "type": "function",
        "function": {
            "name": "get_order",
            "arguments": '{"order_id":"501"}'
        }
    }

    message = Mock(
        content=None,
        tool_calls=[tool_call]
    )

    message.model_dump.return_value = {
        "role": "assistant",
        "tool_calls": [
            tool_call.model_dump.return_value
        ]
    }

    client.chat.completions.create.return_value = Mock(
        choices=[
            Mock(
                message=message,
                finish_reason="tool_calls"
            )
        ],
        usage=None
    )

    result = await provider.complete([], [])

    assert result.finish_reason == "tool_calls"

    assert len(result.tool_calls) == 1

    assert result.tool_calls[0].id == "call_1"

    assert result.tool_calls[0].name == "get_order"

    assert result.tool_calls[0].arguments == (
        '{"order_id":"501"}'
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, retryable",
    [
        (400, False),
        (401, False),
        (403, False),
        (408, True),
        (429, True),
        (503, True)
    ]
)
async def test_async_groq_http_errors(
    status,
    retryable
):

    provider, client = create_provider()

    request = httpx.Request(
        "POST",
        "https://example.com"
    )

    response = httpx.Response(
        status_code=status,
        request=request,
        headers=(
            {"retry-after": "5"}
            if status == 429
            else {}
        )
    )

    client.chat.completions.create.side_effect = (
        groq.APIStatusError(
            "Simulated API error",
            response=response,
            body={}
        )
    )

    with pytest.raises(ProviderError) as caught:

        await provider.complete([], [])

    assert caught.value.code == f"http_{status}"

    assert caught.value.retryable is retryable

    if status == 429:

        assert caught.value.retry_after == 5.0


@pytest.mark.asyncio
async def test_async_groq_connection_error():

    provider, client = create_provider()

    request = httpx.Request(
        "POST",
        "https://example.com"
    )

    client.chat.completions.create.side_effect = (
        groq.APIConnectionError(
            request=request
        )
    )

    with pytest.raises(ProviderError) as caught:

        await provider.complete([], [])

    assert caught.value.code == "connection_error"

    assert caught.value.retryable is True


@pytest.mark.asyncio
async def test_async_groq_tool_use_failed():

    provider, client = create_provider()

    request = httpx.Request(
        "POST",
        "https://example.com"
    )

    response = httpx.Response(
        status_code=400,
        request=request
    )

    client.chat.completions.create.side_effect = (
        groq.BadRequestError(
            "Malformed tool call",
            response=response,
            body={
                "code": "tool_use_failed"
            }
        )
    )

    with pytest.raises(ProviderError) as caught:

        await provider.complete([], [])

    assert caught.value.code == "tool_use_failed"

    assert caught.value.retryable is True
