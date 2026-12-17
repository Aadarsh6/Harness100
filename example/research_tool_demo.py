import os
import json
import asyncio

import httpx2

from dotenv import load_dotenv

from tools.research import search_papers


load_dotenv()


async def main():

    async with httpx2.AsyncClient(
        timeout=15.0,
        follow_redirects=False,
        headers={
            "User-Agent": "Harness100/0.1"
        }
    ) as client:

        result = await search_papers(
            client=client,
            query="fault tolerant distributed systems",
            limit=5,
            mailto=os.getenv("CROSSREF_EMAIL")
        )

        print(json.dumps(result, indent=4))

        assert result["success"], result
        assert 0 < result["count"] <= 5

        print("\n[TEST] Academic search tool passed")


if __name__ == "__main__":

    asyncio.run(main())