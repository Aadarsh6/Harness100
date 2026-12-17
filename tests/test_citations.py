import json

from research.citations import validate_citations


PAPER_A = "https://arxiv.org/abs/2401.12345"

PAPER_B = "https://doi.org/10.1234/example"

UNKNOWN = "https://example.org/unknown-paper"


def make_messages(
    urls,
    tool_name="search_papers",
    success=True
):

    return [
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "call_1",
                    "function": {
                        "name": tool_name
                    }
                }
            ]
        },
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "content": json.dumps({
                "success": success,
                "papers": [
                    {"url": url}
                    for url in urls
                ]
            })
        }
    ]


def test_valid_citations():

    messages = make_messages([PAPER_A, PAPER_B])

    output = (
        f"[Paper A]({PAPER_A})\n"
        f"[Paper B]({PAPER_B})"
    )

    result = validate_citations(output, messages)

    assert result["valid"] is True

    assert result["status"] == "passed"

    assert result["matched_count"] == 2

    assert result["unknown_count"] == 0


def test_unknown_citation():

    messages = make_messages([PAPER_A])

    output = (
        f"[Known]({PAPER_A})\n"
        f"[Unknown]({UNKNOWN})"
    )

    result = validate_citations(output, messages)

    assert result["valid"] is False

    assert result["status"] == "unknown_sources"

    assert result["unknown_urls"] == [UNKNOWN]


def test_missing_citations():

    messages = make_messages([PAPER_A])

    result = validate_citations(
        "Research agents can improve reliability.",
        messages
    )

    assert result["valid"] is False

    assert result["status"] == "missing_citations"


def test_no_retrieved_sources():

    result = validate_citations(
        "Insufficient evidence.",
        []
    )

    assert result["valid"] is False

    assert result["status"] == "no_retrieved_sources"


def test_unrelated_tool_not_evidence():

    messages = make_messages(
        [PAPER_A],
        tool_name="calculate_sum"
    )

    result = validate_citations(
        f"[Paper]({PAPER_A})",
        messages
    )

    assert result["retrieved_count"] == 0

    assert result["valid"] is False


def test_failed_search_not_evidence():

    messages = make_messages(
        [PAPER_A],
        success=False
    )

    result = validate_citations(
        f"[Paper]({PAPER_A})",
        messages
    )

    assert result["retrieved_count"] == 0

    assert result["valid"] is False


def test_duplicate_citations_counted_once():

    messages = make_messages([PAPER_A])

    output = (
        f"[First citation]({PAPER_A})\n"
        f"[Second citation]({PAPER_A})"
    )

    result = validate_citations(output, messages)

    assert result["valid"] is True

    assert result["cited_count"] == 1


def test_url_punctuation():

    url = "https://doi.org/10.1234/example(2026)"

    messages = make_messages([url])

    output = f"See [the paper]({url})."

    result = validate_citations(output, messages)

    assert result["valid"] is True

    assert result["matched_urls"] == [url]

    WEB_URL = "https://redis.io/docs/"


def make_web_messages(urls, success=True):

    return [
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "web_1",
                    "function": {
                        "name": "search_web"
                    }
                }
            ]
        },
        {
            "role": "tool",
            "tool_call_id": "web_1",
            "content": json.dumps({
                "success": success,
                "results": [
                    {"url": url}
                    for url in urls
                ]
            })
        }
    ]


def test_valid_web_citation():

    messages = make_web_messages([WEB_URL])

    result = validate_citations(
        f"[Redis documentation]({WEB_URL})",
        messages
    )

    assert result["valid"] is True

    assert result["matched_count"] == 1


def test_mixed_academic_and_web_citations():

    academic = make_messages([PAPER_A])

    web = make_web_messages([WEB_URL])

    # Both calls belong to one assistant turn.

    messages = [
        {
            "role": "assistant",
            "tool_calls": (
                academic[0]["tool_calls"]
                + web[0]["tool_calls"]
            )
        },
        academic[1],
        web[1]
    ]

    output = (
        f"[Academic paper]({PAPER_A})\n"
        f"[Redis documentation]({WEB_URL})"
    )

    result = validate_citations(
        output,
        messages
    )

    assert result["valid"] is True

    assert result["retrieved_count"] == 2

    assert result["matched_count"] == 2

    assert result["unknown_count"] == 0


def test_unknown_web_citation():

    messages = make_web_messages([WEB_URL])

    result = validate_citations(
        f"[Invented source]({UNKNOWN})",
        messages
    )

    assert result["valid"] is False

    assert result["status"] == "unknown_sources"


def test_failed_web_search_not_evidence():

    messages = make_web_messages(
        [WEB_URL],
        success=False
    )

    result = validate_citations(
        f"[Redis]({WEB_URL})",
        messages
    )

    assert result["valid"] is False

    assert result["retrieved_count"] == 0


def test_wrong_web_evidence_collection():

    messages = make_messages(
        [PAPER_A],
        tool_name="search_web"
    )

    result = validate_citations(
        f"[Paper]({PAPER_A})",
        messages
    )

    assert result["retrieved_count"] == 0

    assert result["valid"] is False