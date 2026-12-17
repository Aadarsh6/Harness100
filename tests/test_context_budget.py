import json

from copy import deepcopy

import pytest

from gateway.errors import ProviderError
from gateway.rate_limiter import estimate_request_tokens

from runtime.context_budget import build_research_context


def create_history(rounds=4):

    messages = [
        {
            "role": "system",
            "content": "Research using available evidence."
        },
        {
            "role": "user",
            "content": "Research AI agent reliability."
        }
    ]

    for step in range(rounds):

        call_id = f"call_{step}"

        messages.append({
            "role": "assistant",
            "content": None,
            "extra_content": {
                "google": {
                    "thought_signature": "test-signature"
                }
            },
            "tool_calls": [{
                "id": call_id,
                "type": "function",
                "function": {
                    "name": "search_papers",
                    "arguments": '{"query":"agent reliability"}'
                }
            }]
        })

        papers = [
            {
                "title": f"Paper {step}-{i}",
                "url": f"https://example.com/{step}/{i}",
                "abstract": (
                    "Synthetic research evidence. " * 60
                ),
                "abstract_truncated": False
            }
            for i in range(3)
        ]

        messages.append({
            "role": "tool",
            "tool_call_id": call_id,
            "content": json.dumps({
                "success": True,
                "papers": papers
            })
        })

    return messages


def test_small_context_unchanged():

    messages = create_history(rounds=1)

    result = build_research_context(messages, [])

    assert result == messages


def test_large_context_fits_budget():

    messages = create_history()

    assert estimate_request_tokens(messages, []) > 6000

    result = build_research_context(messages, [])

    assert estimate_request_tokens(result, []) <= 6000


def test_original_history_unchanged():

    messages = create_history()
    original = deepcopy(messages)

    build_research_context(messages, [])

    assert messages == original


def test_assistant_metadata_preserved():

    messages = create_history()

    result = build_research_context(messages, [])

    for original, projected in zip(messages, result):

        if original["role"] != "tool":

            assert original == projected

        else:

            assert (
                original["tool_call_id"]
                == projected["tool_call_id"]
            )


def test_source_urls_preserved():

    messages = create_history()

    result = build_research_context(messages, [])

    truncated = False

    for original, projected in zip(messages, result):

        if original["role"] != "tool":
            continue

        original_papers = json.loads(
            original["content"]
        )["papers"]

        projected_papers = json.loads(
            projected["content"]
        )["papers"]

        assert len(original_papers) == len(projected_papers)

        for a, b in zip(original_papers, projected_papers):

            assert a["url"] == b["url"]
            assert a["title"] == b["title"]

            if len(b["abstract"]) < len(a["abstract"]):

                assert b["abstract_truncated"] is True
                truncated = True

    assert truncated


def test_uncompressible_context_rejected():

    messages = [{
        "role": "user",
        "content": "x" * 30000
    }]

    with pytest.raises(ProviderError) as error:

        build_research_context(messages, [])

    assert error.value.code == "context_budget_exceeded"