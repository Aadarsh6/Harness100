
import json

from unittest.mock import Mock

import pytest
import groq
import openai
import httpx
import httpx2

from openai.types.chat import ChatCompletion

from gateway.errors import ProviderError
from gateway.providers.groq_provider import GroqProvider
from gateway.providers.openai_provider import (
    OpenAICompatibleProvider
)


# ==========================================
# Shared provider fixture
# ==========================================

@pytest.fixture(
    params=[
        (GroqProvider, groq, httpx),
        (OpenAICompatibleProvider, openai, httpx2)
    ],
    ids=["groq", "openai-compatible"]
)
def adapter(request):

    provider_class, sdk, transport = request.param

    client = Mock()

    provider = provider_class(
        client=client,
        model="mock-model"
    )

    return provider, client, sdk, transport


# ==========================================
# HTTP error classification
# ==========================================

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
def test_http_error_classification(
    adapter,
    status,
    retryable
):

    provider, client, sdk, transport = adapter

    request = transport.Request(
        "POST",
        "https://example.com/chat/completions"
    )

    headers = (
        {"retry-after": "5"}
        if status == 429
        else {}
    )

    response = transport.Response(
        status_code=status,
        request=request,
        headers=headers
    )

    client.chat.completions.create.side_effect = (
        sdk.APIStatusError(
            "Simulated API error",
            response=response,
            body={}
        )
    )

    with pytest.raises(ProviderError) as caught:

        provider.complete([], [])

    error = caught.value

    assert error.code == f"http_{status}"
    assert error.retryable is retryable

    if status == 429:
        assert error.retry_after == 5.0
    else:
        assert error.retry_after is None


# ==========================================
# Connection errors
# ==========================================

def test_connection_error(adapter):

    provider, client, sdk, transport = adapter

    request = transport.Request(
        "POST",
        "https://example.com/chat/completions"
    )

    client.chat.completions.create.side_effect = (
        sdk.APIConnectionError(
            request=request
        )
    )

    with pytest.raises(ProviderError) as caught:

        provider.complete([], [])

    assert caught.value.code == "connection_error"
    assert caught.value.retryable is True


# ==========================================
# Groq-specific malformed tool calls
# ==========================================

def test_groq_tool_use_failed():

    client = Mock()

    provider = GroqProvider(
        client=client,
        model="mock-model"
    )

    request = httpx.Request(
        "POST",
        "https://example.com/chat/completions"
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

        provider.complete([], [])

    assert caught.value.code == "tool_use_failed"
    assert caught.value.retryable is True


# ==========================================
# Gemini metadata preservation
# ==========================================

def test_provider_metadata_preservation():

    client = Mock()

    provider = OpenAICompatibleProvider(
        client=client,
        model="mock-model"
    )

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

    raw_response = {
        "id": "mock-response",
        "object": "chat.completion",
        "created": 0,
        "model": "mock-model",
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {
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
                }
            }
        ],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15
        }
    }

    client.chat.completions.create.return_value = (
        ChatCompletion.model_validate(raw_response)
    )

    result = provider.complete([], [])

    assert result.finish_reason == "tool_calls"
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].name == "get_order"
    assert result.tool_calls[0].id == "call_1"

    assert result.usage.total_tokens == 15

    message = result.to_message()

    assert message["extra_content"] == assistant_metadata

    assert (
        message["tool_calls"][0]["extra_content"]
        == tool_metadata
    )

    # Ensure the message can survive JSON serialization
    restored = json.loads(json.dumps(message))

    assert restored == message
