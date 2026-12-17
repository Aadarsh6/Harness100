import asyncio
import json
import os

import httpx2

from dotenv import load_dotenv

from tools.web_search import AsyncWebSearch


async def main():

    load_dotenv()

    api_key = os.getenv("TAVILY_API_KEY")

    if not api_key:

        raise RuntimeError(
            "TAVILY_API_KEY is not configured"
        )

    async with httpx2.AsyncClient() as client:

        search = AsyncWebSearch(
            client=client,
            api_key=api_key
        )

        result = await search.search_web(
            query="Redis Streams consumer group recovery",
            limit=3
        )

        print(json.dumps(result, indent=4))

        assert result["success"] is True

        assert 1 <= result["count"] <= 3

        print("\n[TEST] Web search passed")


if __name__ == "__main__":

    asyncio.run(main())