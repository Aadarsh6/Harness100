import json

from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import pytest

from runtime.persistent_harness import (
    PersistentAsyncHarness
)


KNOWN = "https://arxiv.org/abs/2401.12345"

UNKNOWN = "https://example.org/fake-paper"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "agent_type,output,papers,expected",
    [
        (
            "research",
            f"[Paper]({KNOWN})",
            [{"url": KNOWN}],
            "passed"
        ),
        (
            "research",
            f"[Fake paper]({UNKNOWN})",
            [{"url": KNOWN}],
            "unknown_sources"
        ),
        (
            "research",
            "Report without citations.",
            [{"url": KNOWN}],
            "missing_citations"
        ),
        (
            "research",
            "Insufficient evidence.",
            [],
            "no_retrieved_sources"
        ),
        (
            "calculator",
            "5050",
            [],
            None
        )
    ]
)
async def test_persistent_citation_validation(
    agent_type,
    output,
    papers,
    expected
):

    repository = Mock()

    registry = Mock()
    registry.get_schemas.return_value = []

    tool_name = (
        "search_papers"
        if agent_type == "research"
        else "calculate_sum"
    )

    tool_content = json.dumps({
        "success": True,
        "papers": papers
    })

    messages = [
        {
            "role": "system",
            "content": "Use available tools."
        },
        {
            "role": "user",
            "content": "Complete the task."
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": tool_name,
                        "arguments": "{}"
                    }
                }
            ]
        },
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "content": tool_content
        }
    ]

    session = {
        "session_id": "test-session",
        "status": "running",
        "agent_type": agent_type,
        "agent_version": 1,
        "provider_name": "gemini",
        "messages": messages,
        "completed_steps": 1,
        "max_steps": 5,
        "version": 2,
        "fencing_token": 1
    }

    response = SimpleNamespace(
        content=output,
        finish_reason="stop",
        tool_calls=[],
        to_message=lambda: {
            "role": "assistant",
            "content": output
        }
    )

    provider = Mock()
    provider.active_provider = "gemini"

    provider.complete = AsyncMock(
        return_value=response
    )

    async def commit_checkpoint(**kwargs):

        return {
            "version": kwargs["expected_version"] + 1,
            "messages": kwargs["messages"],
            "status": "completed",
            "result": kwargs["result"]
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

    assert result["status"] == "finished"

    assert result["output"] == output

    assert result["steps"] == 2

    if expected is None:

        assert "citation_validation" not in result

    else:

        validation = result["citation_validation"]

        assert validation["status"] == expected

        assert validation["valid"] == (
            expected == "passed"
        )

    provider.complete.assert_awaited_once()

    repository.save_checkpoint.assert_awaited_once()

    saved = (
        repository.save_checkpoint
        .await_args.kwargs
    )

    assert saved["result"] == result

    assert saved["fencing_token"] == 1

    # Original tool evidence remains unchanged.

    assert saved["messages"][3]["content"] == tool_content