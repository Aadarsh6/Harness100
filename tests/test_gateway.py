
from unittest.mock import Mock, patch

import pytest

from gateway.base import ModelResponse, TokenUsage
from gateway.errors import ProviderError
from gateway.gateway import LLMGateway


def successful_response():

    return ModelResponse(
        content="Done",
        finish_reason="stop",
        tool_calls=[]
    )


def test_success_without_retry():

    provider = Mock()

    provider.complete.return_value = successful_response()

    gateway = LLMGateway(provider)

    result = gateway.complete([], [])

    assert result.content == "Done"
    assert provider.complete.call_count == 1


@patch("gateway.gateway.time.sleep")
def test_retry_then_success(mock_sleep):

    provider = Mock()

    provider.complete.side_effect = [
        ProviderError("tool_use_failed", retryable=True),
        successful_response()
    ]

    gateway = LLMGateway(provider)

    result = gateway.complete([], [])

    assert result.content == "Done"
    assert provider.complete.call_count == 2
    mock_sleep.assert_called_once_with(1)


@patch("gateway.gateway.time.sleep")
def test_retry_limit(mock_sleep):

    provider = Mock()

    provider.complete.side_effect = ProviderError(
        "server_error",
        retryable=True
    )

    gateway = LLMGateway(provider, max_attempts=3)

    with pytest.raises(ProviderError):
        gateway.complete([], [])

    assert provider.complete.call_count == 3
    assert mock_sleep.call_count == 2


@patch("gateway.gateway.time.sleep")
def test_permanent_error(mock_sleep):

    provider = Mock()

    provider.complete.side_effect = ProviderError(
        "authentication_error",
        retryable=False
    )

    gateway = LLMGateway(provider)

    with pytest.raises(ProviderError):
        gateway.complete([], [])

    assert provider.complete.call_count == 1
    mock_sleep.assert_not_called()


#!What is @patch?
#?We are replacing time.sleep() with a mock function during testing.
#?This means we can verify that the gateway requested a five-second wait without actually waiting five seconds.


@patch("gateway.gateway.time.sleep")
def test_retry_after(mock_sleep):

    provider = Mock()

    provider.complete.side_effect = [
        ProviderError(
            "rate_limit",
            retryable=True,
            retry_after=5
        ),
        successful_response()
    ]

    gateway = LLMGateway(provider)

    result = gateway.complete([], [])

    assert result.content == "Done"
    mock_sleep.assert_called_once_with(5)


def test_token_tracking():

    provider = Mock()

    provider.complete.return_value = ModelResponse(
        content="Done",
        finish_reason="stop",
        tool_calls=[],
        usage=TokenUsage(
            prompt_tokens=100,
            completion_tokens=50,
            total_tokens=150
        )
    )

    gateway = LLMGateway(provider)

    gateway.complete([], [])
    gateway.complete([], [])

    metrics = gateway.get_metrics()

    assert metrics["total_attempts"] == 2
    assert metrics["successful_attempts"] == 2
    assert metrics["prompt_tokens"] == 200
    assert metrics["completion_tokens"] == 100
    assert metrics["total_tokens"] == 300
    assert metrics["responses_with_usage"] == 2
    assert metrics["success_rate"] == 100.0


@patch("gateway.gateway.time.sleep")
def test_retry_metrics(mock_sleep):

    provider = Mock()

    provider.complete.side_effect = [
        ProviderError("server_error", retryable=True),
        successful_response()
    ]

    gateway = LLMGateway(provider)

    gateway.complete([], [])

    metrics = gateway.get_metrics()

    assert metrics["total_attempts"] == 2
    assert metrics["successful_attempts"] == 1
    assert metrics["failed_attempts"] == 1
    assert metrics["retries"] == 1
    assert metrics["success_rate"] == 50.0


@patch("gateway.gateway.time.perf_counter")
def test_latency_tracking(mock_clock):

    mock_clock.side_effect = [10.0, 10.5]

    provider = Mock()

    provider.complete.return_value = successful_response()

    gateway = LLMGateway(provider)

    gateway.complete([], [])

    metrics = gateway.get_metrics()

    assert metrics["total_latency_ms"] == 500.0
    assert metrics["average_latency_ms"] == 500.0

    assert metrics["responses_with_usage"] == 0
