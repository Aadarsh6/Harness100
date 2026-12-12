
import asyncio
import json
import os
import time

import httpx2

from dotenv import load_dotenv

from openai import AsyncOpenAI, DefaultAsyncHttpx2Client

from gateway.providers.async_openai_provider import (
    AsyncOpenAICompatibleProvider
)

from gateway.async_gateway import AsyncLLMGateway

from gateway.async_rate_limiter import (
    AsyncSlidingWindowRateLimiter
)

from gateway.rate_limiter import estimate_request_tokens

from gateway.async_failover import (
    AsyncSessionFailoverProvider
)

from runtime.async_harness import AsyncHarness
from runtime.scheduler import AsyncSessionScheduler

from sandbox.pool import AsyncSandboxPool

from example.sandbox_harness_demo import create_registry


load_dotenv()


# 1. Observe independent session histories

class ObservedProvider(AsyncOpenAICompatibleProvider):

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.tool_results = {}

        self.active = 0
        self.peak = 0

    async def complete(self, messages, tools):

        task = messages[1]["content"]

        self.tool_results[task] = [
            json.loads(message["content"])
            for message in messages
            if message["role"] == "tool"
        ]

        self.active += 1

        self.peak = max(
            self.peak,
            self.active
        )

        try:

            return await super().complete(
                messages=messages,
                tools=tools
            )

        finally:

            self.active -= 1


# 2. Run an independent agent session

async def run_session(number, gateway, pool, provider):

    expected = number * (number + 1) // 2

    task = (
        f"Calculate the sum of integers "
        f"from 0 to {number} inclusive."
    )

    session_provider = AsyncSessionFailoverProvider({
        "gemini": gateway
    })

    registry = create_registry(pool)

    harness = AsyncHarness(
        provider=session_provider,
        registry=registry,
        max_steps=5
    )

    def verify(output):

        return json.loads(output) == {
            "sum": expected
        }

    start = time.perf_counter()

    result = await harness.run(
        task=task,

        instructions=(
            "You must call calculate_sum exactly once "
            f"with number={number}. "
            "Check the tool execution status. "
            "Use the stdout value from the tool result. "
            "Return only valid JSON with one integer "
            "field named sum. No Markdown."
        ),

        verifier=verify
    )

    elapsed = time.perf_counter() - start

    tool_results = provider.tool_results.get(
        task,
        []
    )

    return {
        "number": number,
        "expected": expected,
        **result,
        "tool_results": tool_results,
        "elapsed_seconds": round(elapsed, 3)
    }


# 3. Shared infrastructure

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

        provider = ObservedProvider(
            client=client,
            model=os.getenv("GEMINI_MODEL")
        )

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

        pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        scheduler = AsyncSessionScheduler(
            max_workers=3,
            max_queue_size=5
        )

        scheduler.start()

        numbers = [100, 200, 300]

        start = time.perf_counter()

        try:

            futures = [
                scheduler.submit(
                    lambda n=number: run_session(
                        n,
                        gateway,
                        pool,
                        provider
                    ),
                    timeout=120
                )

                for number in numbers
            ]

            results = await asyncio.gather(
                *futures,
                return_exceptions=True
            )

        finally:

            await scheduler.close()

        elapsed = time.perf_counter() - start

        # 4. Observability

        print("\n--- Agent Results ---")

        print(json.dumps(
            [
                repr(result)
                if isinstance(result, BaseException)
                else result
                for result in results
            ],
            indent=4
        ))

        print("\n--- Scheduler Metrics ---")

        print(json.dumps(
            scheduler.snapshot(),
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

        print("\n--- Summary ---")

        print(f"Sessions: {len(results)}")

        print(
            f"Peak provider concurrency: {provider.peak}"
        )

        print(f"Total elapsed: {elapsed:.2f}s")

        # 5. Verify independent execution

        containers = set()

        for number, result in zip(numbers, results):

            assert not isinstance(result, BaseException)

            assert result["number"] == number

            assert result["status"] == "verified"

            assert result["steps"] == 2

            assert json.loads(result["output"]) == {
                "sum": result["expected"]
            }

            assert len(result["tool_results"]) == 1

            tool = result["tool_results"][0]

            assert tool["status"] == "success"

            assert tool["exit_code"] == 0

            assert int(tool["stdout"].strip()) == (
                result["expected"]
            )

            containers.add(tool["container_name"])

        assert len(containers) == 3

        assert pool.completed == 3

        assert pool.active == 0

        assert pool.admitted == 0

        assert pool.result_counts == {
            "success": 3
        }

        assert 1 <= pool.peak_active <= 2

        assert 1 <= provider.peak <= 2

        assert scheduler.peak_active == 3

        assert scheduler.state == "closed"

        assert scheduler.snapshot()["queued_sessions"] == 0

        assert gateway.get_metrics()["successful_attempts"] == 6

        print(
            "\n[TEST] Concurrent live sandbox agents passed"
        )


if __name__ == "__main__":

    asyncio.run(main())
