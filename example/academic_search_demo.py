import asyncio
import json
import os

import httpx2
from dotenv import load_dotenv

from tools.academic_search import AsyncAcademicSearch


async def main():
    load_dotenv()

    async with httpx2.AsyncClient(
        timeout=15.0,
        follow_redirects=False,
        headers={"User-Agent": "Harness100/0.1"},
    ) as client:
        search = AsyncAcademicSearch(client, mailto=os.getenv("CROSSREF_EMAIL"))
        result = await search.search_papers("large language model agents", limit=5)

    print(json.dumps(result, indent=4, ensure_ascii=False))
    assert result["success"], result
    assert 0 < result["count"] <= 5, "No usable abstracts returned"
    print("\n[TEST] Multi-source academic search passed")


if __name__ == "__main__":
    asyncio.run(main())
