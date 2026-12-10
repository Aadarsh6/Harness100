
import os
import time
import asyncio
import httpx2

from dotenv import load_dotenv

from openai import (
    AsyncOpenAI,
    DefaultAsyncHttpx2Client
)

from gateway.providers.async_openai_provider import (
    AsyncOpenAICompatibleProvider
)


load_dotenv()


async def main():

    async with AsyncOpenAI(
        api_key=os.getenv("GEMINI_API_KEY"),
        base_url=(
            "https://generativelanguage.googleapis.com/"
            "v1beta/openai/"
        ),
        max_retries=0,
        timeout=30.0,
        http_client=DefaultAsyncHttpx2Client(
            transport=httpx2.AsyncHTTPTransport(
                local_address="0.0.0.0"
            ),
            timeout=httpx2.Timeout(
                30.0,
                connect=5.0
            )
        )
    ) as client:

        provider = AsyncOpenAICompatibleProvider(
            client=client,
            model=os.getenv("GEMINI_MODEL")
        )

        messages = [
            {
                "role": "user",
                "content": "Explain TCP in one sentence."
            }
        ]

        start = time.perf_counter()

        response = await provider.complete(
            messages=messages,
            tools=[]
        )

        elapsed = time.perf_counter() - start

        print("Content:", response.content)

        print("Finish reason:", response.finish_reason)

        print("Tool calls:", response.tool_calls)

        print("Usage:", response.usage)

        print(f"Elapsed: {elapsed:.2f}s")

        print(
            "\n[TEST] Async Gemini request completed"
        )


if __name__ == "__main__":

    asyncio.run(main())
