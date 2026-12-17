import json
import re


URL_PATTERN = re.compile(
    r"""https?://[^\s<>"'`]+""",
    re.IGNORECASE
)


def extract_retrieved_urls(messages):

    collections = {
        "search_papers": "papers",
        "search_web": "results"
    }

    urls = set()

    calls = {}

    for message in messages:

        if message.get("role") == "assistant":

            calls = {}

            for call in message.get("tool_calls") or []:

                call_id = call.get("id")

                function = call.get("function") or {}

                if call_id:

                    calls[call_id] = function.get("name")

        elif message.get("role") == "tool":

            call_id = message.get("tool_call_id")

            tool_name = calls.pop(call_id, None)

            collection = collections.get(tool_name)

            if collection is None:

                continue

            try:

                payload = json.loads(message["content"])

            except (ValueError, TypeError, KeyError):

                continue

            if not isinstance(payload, dict):

                continue

            if payload.get("success") is not True:

                continue

            sources = payload.get(collection)

            if not isinstance(sources, list):

                continue

            for source in sources:

                if not isinstance(source, dict):

                    continue

                url = source.get("url")

                if (
                    isinstance(url, str)
                    and url.startswith(
                        ("https://", "http://")
                    )
                ):

                    urls.add(url)

    return urls


def clean_citation_url(url, known_urls):

    # Preserve exact retrieved URLs, including
    # legitimate punctuation in DOI paths.

    while url:

        if url in known_urls:

            return url

        if url[-1] in ".,;:!?":

            url = url[:-1]

            continue

        removed = False

        for opening, closing in (
            ("(", ")"),
            ("[", "]"),
            ("{", "}")
        ):

            if (
                url.endswith(closing)
                and url.count(closing) > url.count(opening)
            ):

                url = url[:-1]

                removed = True

                break

        if not removed:

            break

    return url


def validate_citations(output, messages):

    retrieved = extract_retrieved_urls(messages)

    cited = {
        clean_citation_url(url, retrieved)
        for url in URL_PATTERN.findall(output or "")
    }

    matched = cited & retrieved

    unknown = cited - retrieved

    if unknown:

        status = "unknown_sources"

    elif not retrieved:

        status = "no_retrieved_sources"

    elif not cited:

        status = "missing_citations"

    else:

        status = "passed"

    return {
        "status": status,
        "valid": status == "passed",

        "retrieved_count": len(retrieved),
        "cited_count": len(cited),

        "matched_count": len(matched),
        "unknown_count": len(unknown),

        "matched_urls": sorted(matched),
        "unknown_urls": sorted(unknown)
    }