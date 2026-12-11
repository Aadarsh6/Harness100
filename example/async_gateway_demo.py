
import os
import time
import asyncio
import httpx2
import json

from dotenv import load_dotenv

from openai import (
    AsyncOpenAI,
    DefaultAsyncHttpx2Client
)

from gateway.providers.async_openai_provider import (
    AsyncOpenAICompatibleProvider
)

from gateway.async_gateway import AsyncLLMGateway

from gateway.async_rate_limiter import (
    AsyncSlidingWindowRateLimiter
)


from gateway.rate_limiter import estimate_request_tokens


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

        limiter = AsyncSlidingWindowRateLimiter(
            max_requests=2,
            max_tokens=6000,
            window_seconds=5
        )

        gateway = AsyncLLMGateway(
            provider=provider,
            max_attempts=3,
            rate_limiter=limiter,
            token_estimator=estimate_request_tokens,
            reconcile_usage=True,
            max_concurrency=2
        )

        messages = [
            {
                "role": "user",
                "content": "Explain TCP in one sentence."
            }
        ]

        start = time.perf_counter()

        response = await gateway.complete(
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

        print("\n--- Async Gateway Metrics ---")
        
        print(
            json.dumps(
                gateway.get_metrics(),
                indent=4
            )
        )
        
        print("\n--- Rate Limiter State ---")
        
        print(
            json.dumps(
                await limiter.snapshot(),
                indent=4
            )
        )
        
        assert response.content
        assert response.finish_reason == "stop"
        
        print("\n[TEST] Async gateway checks passed")
        

if __name__ == "__main__":

    asyncio.run(main())
