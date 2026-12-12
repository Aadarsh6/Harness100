
import asyncio
import json
import os
import time

import httpx2

from dotenv import load_dotenv

from openai import (
    AsyncOpenAI,
    DefaultAsyncHttpx2Client
)

from gateway.providers.async_openai_provider import (
    AsyncOpenAICompatibleProvider
)

from gateway.async_gateway import AsyncLLMGateway
from gateway.async_rate_limiter import AsyncSlidingWindowRateLimiter
from gateway.rate_limiter import estimate_request_tokens
from gateway.async_failover import AsyncSessionFailoverProvider

from runtime.async_harness import AsyncHarness

from sandbox.pool import AsyncSandboxPool

from example.sandbox_harness_demo import (
    create_registry,
    verify
)


load_dotenv()


# Record actual tool results received by Gemini

class ObservedProvider(AsyncOpenAICompatibleProvider):

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.tool_results = []

    async def complete(self, messages, tools):

        self.tool_results = [
            json.loads(message["content"])
            for message in messages
            if message["role"] == "tool"
        ]

        return await super().complete(
            messages=messages,
            tools=tools
        )


async def main():

    # 1. Configure real Gemini client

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

        provider = ObservedProvider(
            client=client,
            model=os.getenv("GEMINI_MODEL")
        )

        # 2. Shared LLM gateway

        limiter = AsyncSlidingWindowRateLimiter(
            max_requests=2,
            window_seconds=5,
            max_tokens=6000
        )

        gateway = AsyncLLMGateway(
            provider=provider,
            rate_limiter=limiter,
            token_estimator=estimate_request_tokens,
            reconcile_usage=True,
            max_concurrency=2
        )

        session_provider = AsyncSessionFailoverProvider({
            "gemini": gateway
        })

        # 3. Shared sandbox pool

        pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        registry = create_registry(pool)

        # 4. Agent harness

        harness = AsyncHarness(
            provider=session_provider,
            registry=registry,
            max_steps=5
        )

        start = time.perf_counter()

        result = await harness.run(
            task=(
                "Calculate the sum of all integers "
                "from 0 to 100 inclusive."
            ),

            instructions=(
                "You must call calculate_sum exactly once "
                "with number=100. "
                "Do not calculate the answer yourself. "
                "Check the tool execution status. "
                "Use the stdout value from the tool result. "
                "Return only valid JSON containing "
                "a single integer field named sum. "
                "Do not include Markdown or code fences."
            ),

            verifier=verify
        )

        elapsed = time.perf_counter() - start

        # 5. Observability

        print("\n--- Agent Result ---")

        print(json.dumps(result, indent=4))

        print("\n--- Actual Tool Results ---")

        print(json.dumps(
            provider.tool_results,
            indent=4
        ))

        print("\n--- Sandbox Metrics ---")

        print(json.dumps(
            pool.snapshot(),
            indent=4
        ))

        print("\n--- Gateway Metrics ---")

        print(json.dumps(
            gateway.get_metrics(),
            indent=4
        ))

        print("\n--- Rate Limiter ---")

        print(json.dumps(
            await limiter.snapshot(),
            indent=4
        ))

        print(f"\nElapsed: {elapsed:.2f}s")

        # 6. Verify answer and actual execution

        assert result["status"] == "verified"

        assert json.loads(result["output"]) == {
            "sum": 5050
        }

        assert len(provider.tool_results) == 1

        tool_result = provider.tool_results[0]

        assert tool_result["status"] == "success"

        assert tool_result["exit_code"] == 0

        assert tool_result["stdout"].strip() == "5050"

        assert pool.completed == 1

        assert pool.active == 0

        assert pool.admitted == 0

        assert pool.result_counts == {
            "success": 1
        }

        print(
            "\n[TEST] Live sandbox harness integration passed"
        )


if __name__ == "__main__":

    asyncio.run(main())
