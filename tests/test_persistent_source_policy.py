import json

from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import pytest

from agents.research import create_research_registry

from runtime.persistent_harness import (
    PersistentAsyncHarness
)


KNOWN = "https://example.com/known"

UNKNOWN = "https://example.com/unknown"

QUERY = "Worker failure recovery"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "search_success,sources,requested_url,allowed",
    [
        (True, [KNOWN], KNOWN, True),

        (True, [KNOWN], UNKNOWN, False),

        (False, [KNOWN], KNOWN, False),

        (True, [], KNOWN, False)
    ],
    ids=[
        "retrieved-source-allowed",
        "unknown-source-blocked",
        "failed-search-blocked",
        "user-supplied-url-blocked"
    ]
)
async def test_persistent_source_authorization(
    search_success,
    sources,
    requested_url,
    allowed
):

    # Mock the external extraction service.

    page_fetch = Mock()

    page_fetch.fetch_source = AsyncMock(
        return_value={
            "success": True,
            "url": KNOWN,
            "content": "Extracted research evidence."
        }
    )

    # Use the actual tool registry.

    registry = create_research_registry(
        academic_search=Mock(),
        web_search=Mock(),
        page_fetch=page_fetch
    )

    # Simulate previously committed research evidence.

    messages = [
        {
            "role": "system",
            "content": "Use available research tools."
        },
        {
            "role": "user",
            "content": f"Research {requested_url}"
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "search_1",
                    "type": "function",
                    "function": {
                        "name": "search_web",
                        "arguments": "{}"
                    }
                }
            ]
        },
        {
            "role": "tool",
            "tool_call_id": "search_1",
            "content": json.dumps({
                "success": search_success,
                "results": [
                    {"url": url}
                    for url in sources
                ]
            })
        }
    ]

    session = {
        "session_id": "test-research-session",
        "status": "running",
        "agent_type": "research",
        "agent_version": 3,
        "provider_name": "gemini",
        "messages": messages,
        "completed_steps": 1,
        "max_steps": 5,
        "version": 2,
        "fencing_token": 2
    }

    # Simulate an LLM requesting source extraction.

    arguments = json.dumps({
        "url": requested_url,
        "query": QUERY
    })

    tool_call = SimpleNamespace(
        id="fetch_1",
        name="fetch_source",
        arguments=arguments
    )

    tool_response = SimpleNamespace(
        content=None,
        finish_reason="tool_calls",
        tool_calls=[tool_call],

        to_message=lambda: {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "fetch_1",
                    "type": "function",
                    "function": {
                        "name": "fetch_source",
                        "arguments": arguments
                    }
                }
            ]
        }
    )

    final_output = "Research execution finished."

    final_response = SimpleNamespace(
        content=final_output,
        finish_reason="stop",
        tool_calls=[],

        to_message=lambda: {
            "role": "assistant",
            "content": final_output
        }
    )

    provider = Mock()

    provider.active_provider = "gemini"

    provider.complete = AsyncMock(
        side_effect=[
            tool_response,
            final_response
        ]
    )

    # Simulate persistent checkpoint commits.

    repository = Mock()

    async def commit_checkpoint(**kwargs):

        return {
            "version": kwargs["expected_version"] + 1,
            "messages": kwargs["messages"],

            "status": (
                "completed"
                if kwargs["result"] is not None
                else "running"
            ),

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

    # Inspect the committed extraction result.

    saved = (
        repository.save_checkpoint
        .await_args.kwargs
    )

    tool_message = next(
        message
        for message in saved["messages"]
        if message.get("tool_call_id") == "fetch_1"
    )

    tool_result = json.loads(
        tool_message["content"]
    )

    if allowed:

        page_fetch.fetch_source.assert_awaited_once_with(
            url=requested_url,
            query=QUERY
        )

        assert tool_result["success"] is True

    else:

        page_fetch.fetch_source.assert_not_awaited()

        assert tool_result["success"] is False

        assert tool_result["error"] == (
            "source_not_retrieved"
        )

    assert result["status"] == "finished"

    assert result["steps"] == 3

    assert provider.complete.await_count == 2

    assert repository.save_checkpoint.await_count == 2

    assert saved["fencing_token"] == 2