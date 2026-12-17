from unittest.mock import AsyncMock, Mock

import httpx2
import pytest

from tools.web_search import AsyncWebSearch


def make_response(status=200, payload=None):

    response = Mock()

    response.status_code = status

    response.json.return_value = payload

    return response


@pytest.fixture
def search():

    client = AsyncMock()

    service = AsyncWebSearch(
        client=client,
        api_key="test-key",
        min_interval=0
    )

    return service, client


@pytest.mark.asyncio
async def test_successful_search(search):

    service, client = search

    client.post.return_value = make_response(
        payload={
            "results": [
                {
                    "title": "Redis documentation",
                    "url": "https://redis.io/docs/",
                    "content": "a" * 1000
                },
                {
                    "title": "Duplicate result",
                    "url": "https://redis.io/docs/"
                },
                {
                    "title": "Invalid URL",
                    "url": "file:///etc/passwd"
                },
                {
                    "title": "Python documentation",
                    "url": "https://docs.python.org/",
                    "content": "Python documentation"
                }
            ]
        }
    )

    result = await service.search_web(
        "Redis concurrency",
        limit=2
    )

    assert result["success"] is True

    assert result["count"] == 2

    assert len(result["results"][0]["content"]) == 800

    assert result["results"][0]["content_truncated"]

    request = client.post.await_args.kwargs

    assert request["json"]["max_results"] == 2

    assert request["json"]["search_depth"] == "basic"

    assert request["headers"]["Authorization"] == (
        "Bearer test-key"
    )


@pytest.mark.asyncio
async def test_empty_results(search):

    service, client = search

    client.post.return_value = make_response(
        payload={"results": []}
    )

    result = await service.search_web("test query")

    assert result["success"] is True

    assert result["count"] == 0


@pytest.mark.asyncio
async def test_missing_api_key():

    client = AsyncMock()

    service = AsyncWebSearch(
        client=client,
        api_key=None
    )

    result = await service.search_web("test query")

    assert result["success"] is False

    assert result["error"] == "missing_api_key"

    client.post.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 429, 503])
async def test_http_failure(search, status):

    service, client = search

    client.post.return_value = make_response(
        status=status
    )

    result = await service.search_web("test query")

    assert result["success"] is False

    assert result["error"] == f"http_{status}"


@pytest.mark.asyncio
async def test_timeout(search):

    service, client = search

    client.post.side_effect = TimeoutError()

    result = await service.search_web("test query")

    assert result["success"] is False

    assert result["error"] == "timeout"


@pytest.mark.asyncio
async def test_connection_failure(search):

    service, client = search

    client.post.side_effect = httpx2.ConnectError(
        "Connection failed"
    )

    result = await service.search_web("test query")

    assert result["success"] is False

    assert result["error"] == "connection_error"


@pytest.mark.asyncio
async def test_invalid_response(search):

    service, client = search

    client.post.return_value = make_response(
        payload={"unexpected": True}
    )

    result = await service.search_web("test query")

    assert result["error"] == "invalid_response"


@pytest.mark.asyncio
async def test_invalid_json(search):

    service, client = search

    response = make_response()

    response.json.side_effect = ValueError(
        "Invalid JSON"
    )

    client.post.return_value = response

    result = await service.search_web("test query")

    assert result["error"] == "invalid_json"