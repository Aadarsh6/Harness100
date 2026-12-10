
import os
import time
import asyncio

from dotenv import load_dotenv
from groq import AsyncGroq

from gateway.providers.async_groq_provider import (
    AsyncGroqProvider
)


load_dotenv()


async def main():

    async with AsyncGroq(
        api_key=os.getenv("GROQ_API_KEY"),
        max_retries=0,
        timeout=20.0
    ) as client:

        provider = AsyncGroqProvider(
            client=client,
            model=os.getenv(
                "GROQ_MODEL",
                "openai/gpt-oss-20b"
            )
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

        assert response.content

        assert response.finish_reason == "stop"

        print(
            "\n[TEST] Async Groq request completed"
        )


if __name__ == "__main__":

    asyncio.run(main())
