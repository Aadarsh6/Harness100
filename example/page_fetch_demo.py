import os
import json
import asyncio

import httpx2

from dotenv import load_dotenv
from tools.page_fetch import AsyncPageFetch


async def main():

    load_dotenv()

    async with httpx2.AsyncClient(
        follow_redirects=False
    ) as client:

        service = AsyncPageFetch(
            client=client,
            api_key=os.getenv("TAVILY_API_KEY")
        )

        result = await service.fetch_source(
            url="https://redis.io/docs/latest/commands/xautoclaim/",
            query=(
                "How Redis recovers pending messages "
                "from failed consumers"
            )
        )

        print(json.dumps(
            result,
            indent=4,
            ensure_ascii=True
        ))

        assert result["success"] is True
        assert result["content"]

        print("\n[TEST] Source extraction passed")


if __name__ == "__main__":

    asyncio.run(main())