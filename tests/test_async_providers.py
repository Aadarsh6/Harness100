
import json

from unittest.mock import Mock, AsyncMock

import pytest
import openai
import httpx2

from openai.types.chat import ChatCompletion

from gateway.errors import ProviderError

from gateway.providers.async_openai_provider import (
    AsyncOpenAICompatibleProvider
)


def create_provider():

    client = Mock()

    client.chat.completions.create = AsyncMock()

    provider = AsyncOpenAICompatibleProvider(
        client=client,
        model="mock-model"
    )

    return provider, client


def create_response(message, finish_reason="stop"):

    return ChatCompletion.model_validate({
        "id": "mock-response",
        "object": "chat.completion",
        "created": 0,
        "model": "mock-model",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": message
            }
        ],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15
        }
    })


@pytest.mark.asyncio
async def test_async_text_response():

    provider, client = create_provider()

    client.chat.completions.create.return_value = (
        create_response({
            "role": "assistant",
            "content": "Done"
        })
    )

    result = await provider.complete([], [])

    assert result.content == "Done"

    assert result.finish_reason == "stop"

    assert result.tool_calls == []

    assert result.usage.total_tokens == 15

    client.chat.completions.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_async_metadata_preservation():

    provider, client = create_provider()

    assistant_metadata = {
        "google": {
            "thought_signature": "assistant-signature"
        }
    }

    tool_metadata = {
        "google": {
            "thought_signature": "tool-signature"
        }
    }

    client.chat.completions.create.return_value = (
        create_response(
            message={
                "role": "assistant",
                "content": None,
                "extra_content": assistant_metadata,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "get_order",
                            "arguments": '{"order_id":"501"}'
                        },
                        "extra_content": tool_metadata
                    }
                ]
            },
            finish_reason="tool_calls"
        )
    )

    result = await provider.complete([], [])

    assert len(result.tool_calls) == 1

    assert result.tool_calls[0].name == "get_order"

    message = result.to_message()

    assert message["extra_content"] == assistant_metadata

    assert (
        message["tool_calls"][0]["extra_content"]
        == tool_metadata
    )

    assert json.loads(json.dumps(message)) == message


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
async def test_async_http_error_classification(
    status,
    retryable
):

    provider, client = create_provider()

    request = httpx2.Request(
        "POST",
        "https://example.com"
    )

    response = httpx2.Response(
        status_code=status,
        request=request,
        headers=(
            {"retry-after": "5"}
            if status == 429
            else {}
        )
    )

    client.chat.completions.create.side_effect = (
        openai.APIStatusError(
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
async def test_async_connection_error():

    provider, client = create_provider()

    request = httpx2.Request(
        "POST",
        "https://example.com"
    )

    client.chat.completions.create.side_effect = (
        openai.APIConnectionError(
            request=request
        )
    )

    with pytest.raises(ProviderError) as caught:

        await provider.complete([], [])

    assert caught.value.code == "connection_error"

    assert caught.value.retryable is True


@pytest.mark.asyncio
async def test_async_empty_choices():

    provider, client = create_provider()

    client.chat.completions.create.return_value = Mock(
        choices=[]
    )

    with pytest.raises(ProviderError) as caught:

        await provider.complete([], [])

    assert caught.value.code == "empty_choices"

    assert caught.value.retryable is True
