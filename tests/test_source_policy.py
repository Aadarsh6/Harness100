import json

import pytest

from research.source_policy import authorize_source_fetch


URL = "https://example.com/article"


def retrieved_history(tool_name, collection, success=True):

    return [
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
            "content": json.dumps({
                "success": success,
                collection: [
                    {"url": URL}
                ]
            })
        }
    ]


@pytest.mark.parametrize(
    "tool_name,collection",
    [
        ("search_papers", "papers"),
        ("search_web", "results")
    ]
)
def test_retrieved_source_allowed(
    tool_name,
    collection
):

    messages = retrieved_history(
        tool_name,
        collection
    )

    assert authorize_source_fetch(
        messages,
        json.dumps({"url": URL})
    ) is None


def test_unknown_source_rejected():

    messages = retrieved_history(
        "search_web",
        "results"
    )

    result = authorize_source_fetch(
        messages,
        json.dumps({
            "url": "https://unknown.com/article"
        })
    )

    assert result["error"] == "source_not_retrieved"


def test_failed_search_does_not_authorize():

    messages = retrieved_history(
        "search_web",
        "results",
        success=False
    )

    result = authorize_source_fetch(
        messages,
        json.dumps({"url": URL})
    )

    assert result["error"] == "source_not_retrieved"


def test_empty_history():

    result = authorize_source_fetch(
        [],
        json.dumps({"url": URL})
    )

    assert result["error"] == "source_not_retrieved"


@pytest.mark.parametrize(
    "arguments",
    [
        "invalid json",
        "[]",
        "null"
    ]
)
def test_invalid_arguments(arguments):

    result = authorize_source_fetch(
        [],
        arguments
    )

    assert result["error"] == "invalid_arguments"