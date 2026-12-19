import json

from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from agents.registry import create_agent_profiles
from runtime.context_budget import build_research_context
from gateway.rate_limiter import estimate_request_tokens


@pytest.mark.parametrize(
    "version,expected",
    [
        (1, {"search_papers"}),
        (2, {"search_papers", "search_web"}),
        (3, {
            "search_papers",
            "search_web",
            "fetch_source"
        })
    ]
)
def test_profile_compatibility(version, expected):

    profiles = create_agent_profiles(
        sandbox_pool=object(),
        academic_search=object(),
        web_search=object(),
        page_fetch=object()
    )

    profile = profiles.get("research", version)

    registry = profile.create_registry()

    names = {
        schema["function"]["name"]
        for schema in registry.get_schemas()
    }

    assert names == expected


@pytest.mark.asyncio
async def test_fetch_source_dispatch():

    page_fetch = AsyncMock()

    page_fetch.fetch_source.return_value = {
        "success": True,
        "content": "Extracted evidence."
    }

    profiles = create_agent_profiles(
        sandbox_pool=object(),
        academic_search=object(),
        web_search=object(),
        page_fetch=page_fetch
    )

    registry = profiles.get(
        "research", 3
    ).create_registry()

    result = await registry.execute_async(
        "fetch_source",
        {
            "url": "https://example.com/article",
            "query": "Crash recovery"
        }
    )

    assert result["success"] is True

    page_fetch.fetch_source.assert_awaited_once_with(
        url="https://example.com/article",
        query="Crash recovery"
    )


def test_document_context_compaction():

    messages = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "fetch_source",
                        "arguments": "{}"
                    }
                }
            ]
        },
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "content": json.dumps({
                "success": True,
                "url": "https://example.com/article",
                "content": "x" * 3000,
                "content_truncated": False,
                "content_scope": "query_focused_extract"
            })
        }
    ]

    original = deepcopy(messages)

    projected = build_research_context(
        messages=messages,
        tools=[],
        token_budget=1000
    )

    payload = json.loads(projected[1]["content"])

    assert payload["content_truncated"] is True
    assert payload["context_compacted"] is True

    assert len(payload["content"]) < 3000

    assert payload["url"] == (
        "https://example.com/article"
    )

    assert messages == original

    assert estimate_request_tokens(
        projected, []
    ) <= 1000