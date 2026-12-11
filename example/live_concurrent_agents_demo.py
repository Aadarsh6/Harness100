
import os
import json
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

from gateway.async_gateway import AsyncLLMGateway
from gateway.async_failover import AsyncSessionFailoverProvider
from gateway.async_rate_limiter import AsyncSlidingWindowRateLimiter
from gateway.rate_limiter import estimate_request_tokens

from runtime.async_harness import AsyncHarness

from example.concurrent_agents_demo import (
    ORDERS,
    create_registry
)


load_dotenv()


# Track actual provider concurrency

class TrackedGeminiProvider(
    AsyncOpenAICompatibleProvider
):

    def __init__(self, client, model):

        super().__init__(client, model)

        self.active = 0
        self.peak = 0

    async def complete(self, messages, tools):

        self.active += 1

        self.peak = max(
            self.peak,
            self.active
        )

        try:

            return await super().complete(
                messages,
                tools
            )

        finally:

            self.active -= 1


# Execute an independent session

async def run_session(order_id, gateway):

    failover = AsyncSessionFailoverProvider({
        "gemini": gateway
    })

    harness = AsyncHarness(
        provider=failover,
        registry=create_registry(),
        max_steps=5
    )

    product, destination = ORDERS[order_id]

    def verifier(output):

        try:

            return json.loads(output) == {
                "product": product,
                "destination": destination
            }

        except (ValueError, TypeError):

            return False

    print(f"[SESSION {order_id}] Started")

    start = time.perf_counter()

    result = await harness.run(
        task=(
            "Find the product and shipment "
            f"destination for order {order_id}."
        ),
        instructions=(
            "First use get_order. "
            "Then use track_shipment with the "
            "tracking ID returned by get_order. "
            "Return only a JSON object containing "
            "product and destination. No markdown."
        ),
        verifier=verifier
    )

    elapsed = time.perf_counter() - start

    print(
        f"[SESSION {order_id}] "
        f"{result['status']} in {elapsed:.2f}s"
    )

    return {
        "order_id": order_id,
        "elapsed": round(elapsed, 2),
        "active_provider": failover.active_provider,
        **result
    }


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

        provider = TrackedGeminiProvider(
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
            rate_limiter=limiter,
            token_estimator=estimate_request_tokens,
            reconcile_usage=True,
            max_attempts=3,
            max_concurrency=2
        )

        order_ids = ["501", "502", "503"]

        start = time.perf_counter()

        results = await asyncio.gather(
            *[
                run_session(order_id, gateway)
                for order_id in order_ids
            ],
            return_exceptions=True
        )

        elapsed = time.perf_counter() - start

        # Check for unexpected exceptions

        for result in results:

            if isinstance(result, BaseException):
                raise result

        print("\n--- Agent Results ---")

        print(json.dumps(results, indent=4))

        metrics = gateway.get_metrics()

        print("\n--- Shared Gateway Metrics ---")

        print(json.dumps(metrics, indent=4))

        print("\n--- Shared Rate Limiter ---")

        print(json.dumps(
            await limiter.snapshot(),
            indent=4
        ))

        verified = sum(
            result["status"] == "verified"
            for result in results
        )

        print("\n--- Concurrent Execution Summary ---")

        print("Total sessions:", len(results))
        print("Verified sessions:", verified)
        print("Peak concurrency:", provider.peak)
        print("Provider requests:", metrics["total_attempts"])
        print("Total tokens:", metrics["total_tokens"])
        print(f"Total elapsed: {elapsed:.2f}s")

        assert len(results) == 3

        assert verified == 3

        assert provider.peak <= 2

        assert all(
            result["active_provider"] == "gemini"
            for result in results
        )

        print("\n[TEST] Live concurrent agents passed")


if __name__ == "__main__":

    asyncio.run(main())
