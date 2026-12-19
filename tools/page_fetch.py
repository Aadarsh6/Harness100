import asyncio
import ipaddress
import json

from urllib.parse import urlsplit

import httpx2


class AsyncPageFetch:

    ENDPOINT = "https://api.tavily.com/extract"

    MAX_CONTENT_LENGTH = 3000
    MAX_RESPONSE_BYTES = 128 * 1024

    def __init__(
        self,
        client: httpx2.AsyncClient,
        api_key: str | None,
        timeout: float = 25.0
    ):

        self.client = client
        self.api_key = api_key
        self.timeout = timeout

        self._semaphore = asyncio.Semaphore(2)

    @staticmethod
    def _safe_url(url):

        if (
            not isinstance(url, str)
            or len(url) > 2048
            or any(
                c.isspace() or ord(c) < 32
                for c in url
            )
            or "\\" in url
        ):
            return False

        try:

            parsed = urlsplit(url)

            if (
                parsed.scheme not in ("http", "https")
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.port not in (None, 80, 443)
            ):
                return False

            host = parsed.hostname.lower().rstrip(".")

            if "." not in host:

                return False

            if host.endswith((
                ".localhost",
                ".local",
                ".internal",
                ".test",
                ".invalid",
                ".home.arpa"
            )):

                return False

            if "%" in host:

                return False

            try:

                ipaddress.ip_address(host)

            except ValueError:

                pass

            else:

                # Only accept domain names.

                return False

            return True

        except ValueError:

            return False

    @staticmethod
    def _error(url, code):

        return {
            "success": False,
            "source": "tavily",
            "url": url,
            "content": "",
            "error": code
        }

    async def fetch_source(
        self,
        url: str,
        query: str
    ):

        if not self._safe_url(url):

            return self._error(
                url,
                "invalid_url"
            )

        if (
            not isinstance(query, str)
            or not 1 <= len(query.strip()) <= 300
        ):

            return self._error(
                url,
                "invalid_query"
            )

        if not self.api_key:

            return self._error(
                url,
                "missing_api_key"
            )

        try:

            async with asyncio.timeout(self.timeout):

                async with self._semaphore:

                    async with self.client.stream(
                        "POST",
                        self.ENDPOINT,
                        headers={
                            "Authorization": (
                                f"Bearer {self.api_key}"
                            )
                        },
                        json={
                            "urls": [url],
                            "query": query.strip(),
                            "chunks_per_source": 3,
                            "extract_depth": "basic",
                            "format": "markdown",
                            "include_images": False
                        },
                        timeout=self.timeout,
                        follow_redirects=False
                    ) as response:

                        if response.status_code != 200:

                            return self._error(
                                url,
                                f"http_{response.status_code}"
                            )

                        body = bytearray()

                        async for chunk in response.aiter_bytes():

                            if (
                                len(body) + len(chunk)
                                > self.MAX_RESPONSE_BYTES
                            ):

                                return self._error(
                                    url,
                                    "response_too_large"
                                )

                            body.extend(chunk)

        except (TimeoutError, httpx2.TimeoutException):

            return self._error(url, "timeout")

        except httpx2.RequestError:

            return self._error(url, "request_failed")

        try:

            payload = json.loads(body)

        except (ValueError, UnicodeError):

            return self._error(
                url,
                "invalid_response"
            )

        if not isinstance(payload, dict):

            return self._error(
                url,
                "invalid_response"
            )

        results = payload.get("results")

        if not isinstance(results, list):

            return self._error(
                url,
                "invalid_response"
            )

        for item in results:

            if not isinstance(item, dict):

                continue

            # Do not silently substitute another source.

            if item.get("url") != url:

                continue

            content = item.get("raw_content")

            if not isinstance(content, str):

                continue

            content = content.strip()

            if not content:

                continue

            return {
                "success": True,
                "source": "tavily",
                "url": url,
                "query": query.strip(),
                "content": content[
                    :self.MAX_CONTENT_LENGTH
                ],
                "content_truncated": (
                    len(content)
                    > self.MAX_CONTENT_LENGTH
                ),
                "content_scope": "query_focused_extract"
            }

        return self._error(
            url,
            "extraction_failed"
        )