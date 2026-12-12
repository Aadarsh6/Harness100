
import asyncio
import json

from unittest.mock import Mock, AsyncMock

import pytest

from jsonschema import ValidationError

from gateway.base import ModelResponse, ToolCall
from gateway.errors import ProviderError
from runtime.async_harness import AsyncHarness


def final_response(content="Done", reason="stop"):

    return ModelResponse(
        content=content,
        finish_reason=reason,
        tool_calls=[]
    )


def tool_response(arguments='{"order_id":"501"}'):

    return ModelResponse(
        content=None,
        finish_reason="tool_calls",
        tool_calls=[
            ToolCall(
                id="call_1",
                name="get_order",
                arguments=arguments
            )
        ]
    )


def create_harness(max_steps=10):

    provider = Mock()

    provider.complete = AsyncMock()

    registry = Mock()

    registry.get_schemas.return_value = []

    registry.execute_async = AsyncMock(
        return_value={
            "product": "Keyboard"
        }
    )

    harness = AsyncHarness(
        provider=provider,
        registry=registry,
        max_steps=max_steps
    )

    return harness, provider, registry


# ==========================================
# Multi-step agent execution
# ==========================================

@pytest.mark.asyncio
async def test_async_multi_step_execution():

    harness, provider, registry = create_harness()

    histories = []

    async def complete(messages, tools):

        histories.append([
            dict(message)
            for message in messages
        ])

        if len(histories) == 1:
            return tool_response()

        return final_response("Keyboard")

    provider.complete.side_effect = complete

    result = await harness.run(
        task="Find order 501",
        instructions="Use available tools",
        verifier=lambda output: output == "Keyboard"
    )

    assert result["status"] == "verified"
    assert result["steps"] == 2

    registry.execute_async.assert_awaited_once_with(
        "get_order",
        {"order_id": "501"}
    )

    tool_message = histories[1][-1]

    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == "call_1"

    assert json.loads(
        tool_message["content"]
    )["product"] == "Keyboard"


# ==========================================
# Final response handling
# ==========================================

def broken_verifier(output):

    raise RuntimeError("Verifier failed")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content, reason, verifier, expected",
    [
        ("Done", "stop", None, "finished"),

        (None, "length", None, "incomplete"),

        (
            "Wrong answer",
            "stop",
            lambda output: False,
            "verification_failed"
        ),

        (
            "Done",
            "stop",
            broken_verifier,
            "verification_error"
        )
    ]
)
async def test_final_response_status(
    content,
    reason,
    verifier,
    expected
):

    harness, provider, registry = create_harness()

    provider.complete.return_value = final_response(
        content,
        reason
    )

    result = await harness.run(
        task="Test task",
        instructions="Test instructions",
        verifier=verifier
    )

    assert result["status"] == expected
    assert result["steps"] == 1


# ==========================================
# Execution budget
# ==========================================

@pytest.mark.asyncio
async def test_async_max_steps():

    harness, provider, registry = create_harness(
        max_steps=3
    )

    provider.complete.return_value = tool_response()

    result = await harness.run(
        "Test task",
        "Use tools"
    )

    assert result["status"] == "max_steps_reached"
    assert result["steps"] == 3

    assert provider.complete.await_count == 3


# ==========================================
# Provider failure
# ==========================================

@pytest.mark.asyncio
async def test_async_provider_error():

    harness, provider, registry = create_harness()

    provider.complete.side_effect = ProviderError(
        "http_503",
        retryable=True
    )

    result = await harness.run(
        "Test task",
        "Test instructions"
    )

    assert result["status"] == "provider_error"
    assert result["error"] == "http_503"

    registry.execute_async.assert_not_called()


# ==========================================
# Tool validation
# ==========================================

@pytest.mark.asyncio
async def test_async_tool_validation():

    harness, provider, registry = create_harness()

    registry.execute_async.side_effect = ValidationError(
        "Invalid order ID"
    )

    provider.complete.side_effect = [
        tool_response("invalid-json"),
        tool_response("[]"),
        tool_response('{"order_id":123}'),
        final_response()
    ]

    result = await harness.run(
        "Test task",
        "Use tools"
    )

    assert result["steps"] == 4

    registry.execute_async.assert_awaited_once()

    messages = provider.complete.await_args.kwargs[
        "messages"
    ]

    errors = [
        json.loads(message["content"])["error"]
        for message in messages
        if message["role"] == "tool"
    ]

    assert errors == [
        "Invalid JSON arguments",
        "Arguments must be a JSON object",
        "Argument validation failed"
    ]


# ==========================================
# Concurrent session isolation
# ==========================================

@pytest.mark.asyncio
async def test_concurrent_context_isolation():

    harness_a, provider, registry = create_harness()

    harness_b = AsyncHarness(
        provider=provider,
        registry=registry
    )

    ready = asyncio.Event()

    histories = []

    async def complete(messages, tools):

        histories.append(messages)

        if len(histories) == 2:
            ready.set()

        await ready.wait()

        return final_response(
            messages[1]["content"]
        )

    provider.complete.side_effect = complete

    result_a, result_b = await asyncio.wait_for(
        asyncio.gather(
            harness_a.run("Task A", "Instructions"),
            harness_b.run("Task B", "Instructions")
        ),
        timeout=1
    )

    assert result_a["output"] == "Task A"
    assert result_b["output"] == "Task B"

    assert histories[0] is not histories[1]

    assert histories[0][1]["content"] == "Task A"
    assert histories[1][1]["content"] == "Task B"


# ==========================================
# Cancellation propagation
# ==========================================

@pytest.mark.asyncio
async def test_async_harness_cancellation():

    harness, provider, registry = create_harness()

    started = asyncio.Event()

    async def blocked_provider(messages, tools):

        started.set()

        await asyncio.Event().wait()

    provider.complete.side_effect = blocked_provider

    task = asyncio.create_task(
        harness.run(
            "Test task",
            "Test instructions"
        )
    )

    try:

        await asyncio.wait_for(
            started.wait(),
            timeout=1
        )

        task.cancel()

        with pytest.raises(asyncio.CancelledError):

            await task

        registry.execute_async.assert_not_awaited()

    finally:

        if not task.done():
            task.cancel()

        await asyncio.gather(
            task,
            return_exceptions=True
        )
