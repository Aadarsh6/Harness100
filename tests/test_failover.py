
from unittest.mock import Mock, patch

import pytest

from gateway.base import ModelResponse
from gateway.errors import ProviderError
from gateway.failover import SessionFailoverProvider
from gateway.gateway import LLMGateway


def successful_response():

    return ModelResponse(
        content="Done",
        finish_reason="stop",
        tool_calls=[]
    )


def create_providers():

    primary = Mock()
    secondary = Mock()

    primary.complete.return_value = (
        successful_response()
    )

    secondary.complete.return_value = (
        successful_response()
    )

    failover = SessionFailoverProvider({
        "primary": primary,
        "secondary": secondary
    })

    return failover, primary, secondary


def test_primary_provider_success():

    failover, primary, secondary = (
        create_providers()
    )

    result = failover.complete([], [])

    assert result.content == "Done"

    assert failover.active_provider == "primary"

    assert failover.fallback_count == 0

    secondary.complete.assert_not_called()


def test_retryable_error_triggers_fallback():

    failover, primary, secondary = (
        create_providers()
    )

    primary.complete.side_effect = ProviderError(
        "connection_error",
        retryable=True
    )

    result = failover.complete([], [])

    assert result.content == "Done"

    assert failover.active_provider == "secondary"

    assert failover.fallback_count == 1


def test_permanent_error_does_not_fallback():

    failover, primary, secondary = (
        create_providers()
    )

    primary.complete.side_effect = ProviderError(
        "http_401",
        retryable=False
    )

    with pytest.raises(ProviderError):

        failover.complete([], [])

    secondary.complete.assert_not_called()

    assert failover.active_provider is None


def test_token_budget_fallback():

    failover, primary, secondary = (
        create_providers()
    )

    primary.complete.side_effect = ProviderError(
        "token_budget_exceeded",
        retryable=False
    )

    result = failover.complete([], [])

    assert result.content == "Done"

    assert failover.active_provider == "secondary"


def test_provider_affinity():

    failover, primary, secondary = (
        create_providers()
    )

    primary.complete.side_effect = ProviderError(
        "http_429",
        retryable=True
    )

    failover.complete([], [])
    failover.complete([], [])
    failover.complete([], [])

    assert primary.complete.call_count == 1

    assert secondary.complete.call_count == 3

    assert failover.fallback_count == 1


def test_pinned_provider_failure():

    failover, primary, secondary = (
        create_providers()
    )

    failover.complete([], [])

    primary.complete.side_effect = ProviderError(
        "http_503",
        retryable=True
    )

    with pytest.raises(ProviderError):

        failover.complete([], [])

    secondary.complete.assert_not_called()

    assert failover.active_provider == "primary"


def test_all_providers_fail():

    failover, primary, secondary = (
        create_providers()
    )

    primary.complete.side_effect = ProviderError(
        "connection_error",
        retryable=True
    )

    secondary.complete.side_effect = ProviderError(
        "http_503",
        retryable=True
    )

    with pytest.raises(ProviderError) as caught:

        failover.complete([], [])

    assert caught.value.code == "http_503"

    assert failover.active_provider is None

    assert failover.fallback_count == 1

    assert len(failover.selection_errors) == 2


def test_independent_session_affinity():

    first, primary, secondary = create_providers()

    second = SessionFailoverProvider({
        "primary": primary,
        "secondary": secondary
    })

    primary.complete.side_effect = [
        ProviderError(
            "connection_error",
            retryable=True
        ),
        successful_response()
    ]

    first.complete([], [])
    second.complete([], [])

    assert first.active_provider == "secondary"

    assert second.active_provider == "primary"


def test_existing_history_rejected():

    failover, primary, secondary = (
        create_providers()
    )

    messages = [
        {
            "role": "assistant",
            "content": "Previous response"
        }
    ]

    with pytest.raises(ValueError):

        failover.complete(messages, [])

    primary.complete.assert_not_called()

    secondary.complete.assert_not_called()


@patch("gateway.gateway.time.sleep")
def test_gateway_retries_before_failover(mock_sleep):

    primary = Mock()
    secondary = Mock()

    primary.complete.side_effect = ProviderError(
        "http_503",
        retryable=True
    )

    secondary.complete.return_value = (
        successful_response()
    )

    primary_gateway = LLMGateway(
        provider=primary,
        max_attempts=3
    )

    secondary_gateway = LLMGateway(
        provider=secondary,
        max_attempts=3
    )

    failover = SessionFailoverProvider({
        "primary": primary_gateway,
        "secondary": secondary_gateway
    })

    result = failover.complete([], [])

    assert result.content == "Done"

    assert primary.complete.call_count == 3

    assert secondary.complete.call_count == 1

    assert failover.active_provider == "secondary"

    assert mock_sleep.call_count == 2
