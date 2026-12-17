import json

from copy import deepcopy

import pytest

from gateway.errors import ProviderError
from gateway.rate_limiter import estimate_request_tokens

from runtime.context_budget import build_research_context


@pytest.mark.parametrize(
    "include_academic",
    [False, True]
)
def test_web_context_compaction(include_academic):

    calls = [
        {
            "id": "web_1",
            "function": {
                "name": "search_web"
            }
        }
    ]

    web_result = {
        "role": "tool",
        "tool_call_id": "web_1",
        "content": json.dumps({
            "success": True,
            "results": [
                {
                    "title": "Redis documentation",
                    "url": "https://redis.io/docs/",
                    "content": "w" * 800
                }
            ]
        })
    }

    results = [web_result]

    if include_academic:

        calls.append({
            "id": "paper_1",
            "function": {
                "name": "search_papers"
            }
        })

        results.append({
            "role": "tool",
            "tool_call_id": "paper_1",
            "content": json.dumps({
                "success": True,
                "papers": [
                    {
                        "title": "Agent reliability",
                        "url": "https://arxiv.org/abs/2401.12345",
                        "abstract": "a" * 1600
                    }
                ]
            })
        })

    messages = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": calls,
            "extra_content": {
                "provider_metadata": "preserve-me"
            }
        },
        *results
    ]

    original = deepcopy(messages)

    # Calculate a budget using the smallest supported
    # evidence representation.

    minimum = deepcopy(messages)

    for message in minimum[1:]:

        payload = json.loads(message["content"])

        if "results" in payload:

            source = payload["results"][0]

            source["content"] = "w" * 300

            source["content_truncated"] = True

        else:

            source = payload["papers"][0]

            source["abstract"] = "a" * 300

            source["abstract_truncated"] = True

        payload["context_compacted"] = True

        message["content"] = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":")
        )

    budget = estimate_request_tokens(minimum, [])

    assert estimate_request_tokens(
        messages, []
    ) > budget

    projected = build_research_context(
        messages,
        tools=[],
        token_budget=budget
    )

    assert estimate_request_tokens(
        projected, []
    ) <= budget

    # Original persisted evidence must remain unchanged.

    assert messages == original

    # Assistant message and metadata must be preserved.

    assert projected[0] == original[0]

    web = json.loads(projected[1]["content"])

    assert web["results"][0]["url"] == (
        "https://redis.io/docs/"
    )

    assert web["results"][0]["content_truncated"]

    if include_academic:

        academic = json.loads(
            projected[2]["content"]
        )

        assert academic["papers"][0]["abstract_truncated"]

        assert academic["papers"][0]["url"] == (
            "https://arxiv.org/abs/2401.12345"
        )


def test_unrelated_tool_not_compacted():

    messages = [
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "other_1",
                    "function": {
                        "name": "unrelated_tool"
                    }
                }
            ]
        },
        {
            "role": "tool",
            "tool_call_id": "other_1",
            "content": json.dumps({
                "results": [
                    {
                        "content": "x" * 10000
                    }
                ]
            })
        }
    ]

    original = deepcopy(messages)

    with pytest.raises(ProviderError) as error:

        build_research_context(
            messages,
            tools=[],
            token_budget=1000
        )

    assert error.value.code == (
        "context_budget_exceeded"
    )

    assert messages == original