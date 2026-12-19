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


RESEARCH_FIELDS = {
    "search_papers": (
        "papers",
        "abstract",
        "abstract_truncated"
    ),

    "search_web": (
        "results",
        "content",
        "content_truncated"
    ),

    "fetch_source": (
        None,
        "content",
        "content_truncated"
    )
}   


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

            tool_name = calls.get(call_id)

            fields = RESEARCH_FIELDS.get(tool_name)

            if fields is None:

                continue

            collection, text_field, truncated_flag = fields

            try:

                payload = json.loads(message["content"])

            except (ValueError, TypeError, KeyError):

                continue

            if (
                isinstance(payload, dict)
                and (
                    collection is None
                    or isinstance(payload.get(collection), list)
                )
            ):

                results.append((
                    message,
                    payload,
                    collection,
                    text_field,
                    truncated_flag
                ))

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

    # First, remove unnecessary JSON whitespace.

    for message, payload, _, _, _ in results:

        message["content"] = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":")
        )

        if fits():

            return projected

    # Progressively shorten older research evidence.

    for max_chars in ABSTRACT_LIMITS:

        for (
            message,
            payload,
            collection,
            text_field,
            truncated_flag
        ) in results:

            changed = False

            sources = (
                [payload]
                if collection is None
                else payload[collection]
            )

            for source in sources:

                if not isinstance(source, dict):

                    continue

                content = source.get(text_field)

                if (
                    isinstance(content, str)
                    and len(content) > max_chars
                ):

                    source[text_field] = (
                        content[:max_chars].rstrip()
                    )

                    source[truncated_flag] = True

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