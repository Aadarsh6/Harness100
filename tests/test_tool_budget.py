import json

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import pytest

from runtime.persistent_harness import (
    PersistentAsyncHarness
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "previous,requested,expected_reason",
    [
        (0, 5, "response_tool_limit"),

        (11, 2, "session_tool_limit"),

        (8, 4, None),

        (12, 0, None),

        (12, 1, "session_tool_limit")
    ],
    ids=[
        "oversized-response-blocked",
        "session-budget-blocked",
        "exact-budget-allowed",
        "final-response-allowed",
        "recovered-budget-exhausted"
    ]
)
async def test_persistent_tool_budget(
    previous,
    requested,
    expected_reason
):

    messages = [
        {
            "role": "system",
            "content": "Use available tools."
        },
        {
            "role": "user",
            "content": "Calculate a sum."
        }
    ]

    # Simulate previously committed tool batches.

    completed_steps = 0

    for start in range(0, previous, 4):

        calls = [
            {
                "id": f"old_{i}",
                "type": "function",
                "function": {
                    "name": "calculate_sum",
                    "arguments": '{"number": 100}'
                }
            }
            for i in range(
                start,
                min(start + 4, previous)
            )
        ]

        messages.append({
            "role": "assistant",
            "content": None,
            "tool_calls": calls
        })

        for call in calls:

            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": '{"sum": 5050}'
            })

        completed_steps += 1

    original_messages = deepcopy(messages)

    session = {
        "session_id": "budget-test",
        "status": "running",
        "agent_type": "calculator",
        "agent_version": 1,
        "provider_name": "gemini",
        "messages": messages,
        "completed_steps": completed_steps,
        "max_steps": completed_steps + 2,
        "version": completed_steps + 1,
        "fencing_token": 2
    }

    # Prepare a simulated tool-call batch.

    tool_calls = [
        SimpleNamespace(
            id=f"new_{i}",
            name="calculate_sum",
            arguments='{"number": 100}'
        )
        for i in range(requested)
    ]

    tool_response = SimpleNamespace(
        content=None,
        finish_reason="tool_calls",
        tool_calls=tool_calls,

        to_message=lambda: {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": call.arguments
                    }
                }
                for call in tool_calls
            ]
        }
    )

    final_response = SimpleNamespace(
        content="5050",
        finish_reason="stop",
        tool_calls=[],

        to_message=lambda: {
            "role": "assistant",
            "content": "5050"
        }
    )

    provider = Mock()
    provider.active_provider = "gemini"

    provider.complete = AsyncMock(
        side_effect=(
            [tool_response, final_response]
            if requested
            else [final_response]
        )
    )

    registry = Mock()

    registry.get_schemas.return_value = []

    registry.execute_async = AsyncMock(
        return_value={"sum": 5050}
    )

    repository = Mock()

    async def commit_checkpoint(**kwargs):

        result = kwargs["result"]

        if result is None:

            status = "running"

        elif result["status"] == "tool_budget_exceeded":

            status = "failed"

        else:

            status = "completed"

        return {
            "version": kwargs["expected_version"] + 1,
            "messages": deepcopy(kwargs["messages"]),
            "status": status,
            "result": result
        }

    repository.save_checkpoint = AsyncMock(
        side_effect=commit_checkpoint
    )

    harness = PersistentAsyncHarness(
        provider=provider,
        registry=registry,
        repository=repository
    )

    result = await harness.run_claimed_session(
        session
    )

    saved = (
        repository.save_checkpoint
        .await_args.kwargs
    )

    if expected_reason:

        assert result["status"] == (
            "tool_budget_exceeded"
        )

        assert result["reason"] == expected_reason

        assert result["previous_tool_calls"] == previous

        assert result["requested_tool_calls"] == requested

        registry.execute_async.assert_not_awaited()

        assert saved["messages"] == original_messages

        repository.save_checkpoint.assert_awaited_once()

        provider.complete.assert_awaited_once()

    else:

        assert result["status"] == "finished"

        assert result["output"] == "5050"

        assert registry.execute_async.await_count == (
            requested
        )

    assert saved["fencing_token"] == 2