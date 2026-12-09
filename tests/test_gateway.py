
from unittest.mock import Mock, patch

import pytest

from gateway.base import ModelResponse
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
