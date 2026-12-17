import asyncio

from urllib.parse import urlsplit

import httpx2


class AsyncWebSearch:

    ENDPOINT = "https://api.tavily.com/search"

    MAX_TITLE_LENGTH = 300
    MAX_CONTENT_LENGTH = 800

    def __init__(
        self,
        client,
        api_key,
        min_interval=0.5,
        timeout=25.0
    ):

        self.client = client
        self.api_key = api_key

        self.min_interval = min_interval
        self.timeout = timeout

        self._lock = asyncio.Lock()

        self._last_request = float("-inf")

    @staticmethod
    def _safe_url(url):

        if not isinstance(url, str):

            return False

        if len(url) > 2048:

            return False

        if any(char.isspace() for char in url):

            return False

        try:

            parsed = urlsplit(url)

            return bool(
                parsed.scheme in {"http", "https"}
                and parsed.hostname
                and parsed.username is None
                and parsed.password is None
            )

        except ValueError:

            return False

    @staticmethod
    def _error(query, code):

        return {
            "success": False,
            "source": "tavily",
            "query": query,
            "count": 0,
            "results": [],
            "error": code
        }

    def _normalize(self, items, limit):

        results = []

        seen = set()

        for item in items:

            if not isinstance(item, dict):

                continue

            url = item.get("url")

            if not self._safe_url(url):

                continue

            if url in seen:

                continue

            seen.add(url)

            title = item.get("title")

            if not isinstance(title, str):

                title = "Untitled"

            content = item.get("content")

            if not isinstance(content, str):

                content = ""

            content = content.strip()

            results.append({
                "title": (
                    title.strip() or "Untitled"
                )[:self.MAX_TITLE_LENGTH],

                "url": url,

                "content": content[
                    :self.MAX_CONTENT_LENGTH
                ],

                "content_truncated": (
                    len(content) > self.MAX_CONTENT_LENGTH
                ),

                "source_type": "web",

                "source": "tavily"
            })

            if len(results) >= limit:

                break

        return results

    async def search_web(self, query, limit=3):

        if not isinstance(query, str):

            raise ValueError("Query must be a string")

        query = query.strip()

        if not 1 <= len(query) <= 300:

            raise ValueError("Invalid query length")

        if type(limit) is not int or not 1 <= limit <= 3:

            raise ValueError("Limit must be between 1 and 3")

        if not self.api_key:

            return self._error(
                query,
                "missing_api_key"
            )

        try:

            async with asyncio.timeout(self.timeout):

                async with self._lock:

                    loop = asyncio.get_running_loop()

                    delay = (
                        self.min_interval
                        - (loop.time() - self._last_request)
                    )

                    if delay > 0:

                        await asyncio.sleep(delay)

                    self._last_request = loop.time()

                    response = await self.client.post(
                        self.ENDPOINT,

                        headers={
                            "Authorization": (
                                f"Bearer {self.api_key}"
                            )
                        },

                        json={
                            "query": query,
                            "search_depth": "basic",
                            "max_results": limit,
                            "include_answer": False,
                            "include_raw_content": False,
                            "include_images": False,
                            "auto_parameters": False
                        },

                        timeout=self.timeout,

                        follow_redirects=False
                    )

        except (TimeoutError, httpx2.TimeoutException):

            return self._error(query, "timeout")

        except httpx2.RequestError:

            return self._error(query, "connection_error")

        if response.status_code != 200:

            return self._error(
                query,
                f"http_{response.status_code}"
            )

        try:

            payload = response.json()

        except ValueError:

            return self._error(
                query,
                "invalid_json"
            )

        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("results"), list)
        ):

            return self._error(
                query,
                "invalid_response"
            )

        results = self._normalize(
            payload["results"],
            limit
        )

        return {
            "success": True,
            "source": "tavily",
            "query": query,
            "count": len(results),
            "results": results
        }