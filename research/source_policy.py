import json

from research.citations import extract_retrieved_urls


def authorize_source_fetch(messages, arguments):

    try:

        payload = json.loads(arguments)

    except (ValueError, TypeError):

        return {
            "success": False,
            "error": "invalid_arguments"
        }

    if not isinstance(payload, dict):

        return {
            "success": False,
            "error": "invalid_arguments"
        }

    url = payload.get("url")

    if (
        not isinstance(url, str)
        or url not in extract_retrieved_urls(messages)
    ):

        return {
            "success": False,
            "error": "source_not_retrieved"
        }

    return None