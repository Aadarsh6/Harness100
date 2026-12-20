import json

from benchmarks.research_eval import evaluate_session


URL = "https://example.com/article"


def make_session(output):

    return {
        "session_id": "test-session",
        "agent_type": "research",
        "agent_version": 3,
        "provider_name": "simulated",
        "status": "completed",
        "messages": [
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "function": {
                            "name": "search_web",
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
                    "results": [
                        {"url": URL}
                    ]
                })
            }
        ],
        "result": {
            "status": "finished",
            "output": output
        }
    }


def test_valid_report():

    session = make_session(
        f"## Findings\n"
        f"According to the [retrieved source]({URL}), "
        f"the mechanism supports recovery."
    )

    result = evaluate_session(session)

    assert result["integrity_passed"] is True
    assert result["matched_citations"] == 1
    assert result["in_body_matched_citations"] == 1


def test_unknown_citation():

    session = make_session(
        "Evidence: https://unknown.com/article"
    )

    result = evaluate_session(session)

    assert result["integrity_passed"] is False
    assert result["unknown_citations"] == 1


def test_bibliography_only():

    session = make_session(
        "## Findings\n"
        "The mechanism supports recovery.\n\n"
        "## Source Links\n"
        f"- [Source]({URL})"
    )

    result = evaluate_session(session)

    assert result["integrity_passed"] is True
    assert result["matched_citations"] == 1
    assert result["in_body_matched_citations"] == 0
    assert result["warnings"]


def test_missing_evidence():

    session = make_session(
        "No evidence was available."
    )

    session["messages"] = []

    result = evaluate_session(session)

    assert result["integrity_passed"] is False
    assert result["citation_status"] == "no_retrieved_sources"


def test_failed_session():

    session = make_session("")

    session["status"] = "failed"
    session["result"]["status"] = "provider_error"

    result = evaluate_session(session)

    assert result["integrity_passed"] is False
    assert result["checks"]["session_completed"] is False