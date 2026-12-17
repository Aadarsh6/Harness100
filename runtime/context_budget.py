import json

from copy import deepcopy

from gateway.errors import ProviderError
from gateway.rate_limiter import estimate_request_tokens


RESEARCH_CONTEXT_BUDGET = 6000

ABSTRACT_LIMITS = (
    1200,
    800,
    500,
    300
)


def _research_results(messages):

    results = []
    calls = {}

    for message in messages:

        if message.get("role") == "assistant":

            calls = {
                call["id"]: call["function"]["name"]
                for call in message.get("tool_calls") or []
            }

        elif message.get("role") == "tool":

            call_id = message.get("tool_call_id")

            if calls.get(call_id) != "search_papers":
                continue

            try:

                payload = json.loads(message["content"])

            except (ValueError, TypeError, KeyError):
                continue

            if (
                isinstance(payload, dict)
                and isinstance(payload.get("papers"), list)
            ):

                results.append((message, payload))

    return results


def build_research_context(
    messages,
    tools,
    token_budget=RESEARCH_CONTEXT_BUDGET
):

    # Never modify the persistent conversation history.

    projected = deepcopy(messages)

    def fits():

        return (
            estimate_request_tokens(projected, tools)
            <= token_budget
        )

    if fits():

        return projected

    results = _research_results(projected)

    # First, remove unnecessary JSON whitespace and escaping.

    for message, payload in results:

        message["content"] = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":")
        )

        if fits():

            return projected

    # Progressively shorten older research evidence.

    for max_chars in ABSTRACT_LIMITS:

        for message, payload in results:

            changed = False

            for paper in payload["papers"]:

                if not isinstance(paper, dict):
                    continue

                abstract = paper.get("abstract")

                if (
                    isinstance(abstract, str)
                    and len(abstract) > max_chars
                ):

                    paper["abstract"] = (
                        abstract[:max_chars].rstrip()
                    )

                    paper["abstract_truncated"] = True

                    changed = True

            if changed:

                payload["context_compacted"] = True

                message["content"] = json.dumps(
                    payload,
                    ensure_ascii=False,
                    separators=(",", ":")
                )

                if fits():

                    return projected

    # Do not silently discard the remaining evidence.

    raise ProviderError(
        code="context_budget_exceeded",
        retryable=False
    )