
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
from gateway.async_rate_limiter import AsyncSlidingWindowRateLimiter
from gateway.rate_limiter import estimate_request_tokens
from gateway.async_failover import AsyncSessionFailoverProvider
from gateway.base import AsyncBaseProvider
from gateway.errors import ProviderError

from runtime.async_harness import AsyncHarness
from runtime.tools import ToolRegistry


load_dotenv()


# ==========================================
# 1. Define tools
# ==========================================

def get_order(order_id: str):

    return {
        "order_id": order_id,
        "product": "Keyboard",
        "tracking_id": "TR-582"
    }


def track_shipment(tracking_id: str):

    return {
        "tracking_id": tracking_id,
        "status": "In transit",
        "location": "Delhi"
    }


# ==========================================
# 2. Create tool registry
# ==========================================

def create_registry():

    registry = ToolRegistry()

    registry.register(
        function=get_order,
        description="Retrieve order details using an order ID",
        parameters={
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "string"
                }
            },
            "required": ["order_id"],
            "additionalProperties": False
        }
    )

    registry.register(
        function=track_shipment,
        description="Track a shipment using its tracking ID",
        parameters={
            "type": "object",
            "properties": {
                "tracking_id": {
                    "type": "string"
                }
            },
            "required": ["tracking_id"],
            "additionalProperties": False
        }
    )

    return registry


# ==========================================
# 3. Deterministic verifier
# ==========================================

def verify_result(output):

    try:

        result = json.loads(output)

        return result == {
            "product": "Keyboard",
            "destination": "Delhi"
        }

    except (json.JSONDecodeError, TypeError):

        return False

# ==========================================
# Simulated Provider:
# ==========================================


class FaultyAsyncProvider(AsyncBaseProvider):

    async def complete(self, messages, tools):

        print("[FAULT INJECTION] Simulating HTTP 503")

        raise ProviderError(
            code="http_503",
            retryable=True
        )



# ==========================================
# 4. Main asynchronous execution
# ==========================================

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

        # Provider

        provider = AsyncOpenAICompatibleProvider(
            client=client,
            model=os.getenv("GEMINI_MODEL")
        )

        # Rate limiter

        limiter = AsyncSlidingWindowRateLimiter(
            max_requests=2,
            max_tokens=6000,
            window_seconds=5
        )

        # Gateway

        gateway = AsyncLLMGateway(
            provider=provider,
            max_attempts=3,
            rate_limiter=limiter,
            token_estimator=estimate_request_tokens,
            reconcile_usage=True,
            max_concurrency=2
        )

        # Session failover

        primary_gateway = AsyncLLMGateway(
            provider=FaultyAsyncProvider(),
            max_attempts=3,
            max_concurrency=2
        )

        failover = AsyncSessionFailoverProvider({
            "simulated_primary": primary_gateway,
            "gemini": gateway
        })

        # Tool registry

        registry = create_registry()

        # Agent harness

        harness = AsyncHarness(
            provider=failover,
            registry=registry,
            max_steps=10
        )

        task = (
            "Find the product and shipment destination "
            "for order 501."
        )

        instructions = (
            "Use get_order to retrieve the order details. "
            "Use track_shipment with the returned tracking ID. "
            "Return only a JSON object containing product "
            "and destination. Do not use markdown."
        )

        # Execute agent

        start = time.perf_counter()

        result = await harness.run(
            task=task,
            instructions=instructions,
            verifier=verify_result
        )

        elapsed = time.perf_counter() - start

        # Results and observability

        print("\n--- Agent Result ---")
        print(json.dumps(result, indent=4))

        print("\n--- Gateway Metrics ---")
        print(json.dumps(
            gateway.get_metrics(),
            indent=4
        ))

        print("\n--- Failover Metrics ---")
        print(json.dumps(
            failover.get_metrics(),
            indent=4
        ))

        print("\n--- Rate Limiter State ---")
        print(json.dumps(
            await limiter.snapshot(),
            indent=4
        ))

        print(f"\nTotal execution time: {elapsed:.2f}s")

        # Verify integration

        print("\n--- Simulated Primary Metrics ---")

        primary_metrics = primary_gateway.get_metrics()
        
        print(json.dumps(primary_metrics, indent=4))
        
        assert primary_metrics["total_attempts"] == 3
        
        assert primary_metrics["failed_attempts"] == 3
        
        assert primary_metrics["retries"] == 2
        
        assert failover.fallback_count == 1
        
        assert failover.active_provider == "gemini"
        
        assert result["status"] == "verified"
        
        print("\n[TEST] Async fault injection passed")

if __name__ == "__main__":

    asyncio.run(main())
