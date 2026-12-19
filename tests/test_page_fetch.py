import httpx2
import pytest

from tools.page_fetch import AsyncPageFetch


URL = "https://example.com/article"

QUERY = "Distributed failure recovery"


@pytest.mark.asyncio
async def test_successful_extraction():

    def handler(request):

        assert str(request.url) == (
            "https://api.tavily.com/extract"
        )

        assert request.headers["Authorization"] == (
            "Bearer test-key"
        )

        return httpx2.Response(
            200,
            json={
                "results": [
                    {
                        "url": URL,
                        "raw_content": "Research evidence."
                    }
                ],
                "failed_results": []
            }
        )

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler)
    ) as client:

        service = AsyncPageFetch(client, "test-key")

        result = await service.fetch_source(URL, QUERY)

    assert result["success"] is True
    assert result["url"] == URL
    assert result["content"] == "Research evidence."
    assert result["content_truncated"] is False


@pytest.mark.asyncio
async def test_content_truncation():

    def handler(request):

        return httpx2.Response(
            200,
            json={
                "results": [
                    {
                        "url": URL,
                        "raw_content": "x" * 5000
                    }
                ],
                "failed_results": []
            }
        )

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler)
    ) as client:

        service = AsyncPageFetch(client, "test-key")

        result = await service.fetch_source(URL, QUERY)

    assert result["success"] is True
    assert len(result["content"]) == 3000
    assert result["content_truncated"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://localhost",
        "http://127.0.0.1",
        "http://192.168.1.10",
        "https://user:password@example.com",
        "https://service.internal"
    ]
)
async def test_invalid_urls(url):

    def handler(request):

        pytest.fail("Unexpected HTTP request")

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler)
    ) as client:

        service = AsyncPageFetch(client, "test-key")

        result = await service.fetch_source(url, QUERY)

    assert result["success"] is False
    assert result["error"] == "invalid_url"


@pytest.mark.asyncio
async def test_missing_api_key():

    async with httpx2.AsyncClient() as client:

        service = AsyncPageFetch(client, None)

        result = await service.fetch_source(URL, QUERY)

    assert result["success"] is False
    assert result["error"] == "missing_api_key"


@pytest.mark.asyncio
async def test_extraction_failure():

    def handler(request):

        return httpx2.Response(
            200,
            json={
                "results": [],
                "failed_results": [
                    {
                        "url": URL,
                        "error": "Unavailable"
                    }
                ]
            }
        )

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler)
    ) as client:

        service = AsyncPageFetch(client, "test-key")

        result = await service.fetch_source(URL, QUERY)

    assert result["success"] is False
    assert result["error"] == "extraction_failed"


@pytest.mark.asyncio
async def test_mismatched_source():

    def handler(request):

        return httpx2.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://other.com/article",
                        "raw_content": "Different source."
                    }
                ]
            }
        )

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler)
    ) as client:

        service = AsyncPageFetch(client, "test-key")

        result = await service.fetch_source(URL, QUERY)

    assert result["success"] is False


@pytest.mark.asyncio
async def test_oversized_response():

    def handler(request):

        return httpx2.Response(
            200,
            content=b"x" * (129 * 1024)
        )

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler)
    ) as client:

        service = AsyncPageFetch(client, "test-key")

        result = await service.fetch_source(URL, QUERY)

    assert result["success"] is False
    assert result["error"] == "response_too_large"


@pytest.mark.asyncio
async def test_http_error():

    def handler(request):

        return httpx2.Response(429)

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler)
    ) as client:

        service = AsyncPageFetch(client, "test-key")

        result = await service.fetch_source(URL, QUERY)

    assert result["success"] is False
    assert result["error"] == "http_429"