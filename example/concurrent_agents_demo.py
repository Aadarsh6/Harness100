
import asyncio
import json
import time

from gateway.base import (
    AsyncBaseProvider,
    ModelResponse,
    ToolCall
)

from gateway.async_gateway import AsyncLLMGateway
from gateway.async_failover import AsyncSessionFailoverProvider
from gateway.async_rate_limiter import AsyncSlidingWindowRateLimiter

from runtime.async_harness import AsyncHarness
from runtime.tools import ToolRegistry


ORDERS = {
    "501": ("Keyboard", "Delhi"),
    "502": ("Mouse", "Mumbai"),
    "503": ("Monitor", "Pune"),
    "504": ("Laptop", "Chennai"),
    "505": ("Headphones", "Bangalore")
}


# 1. Tools

def get_order(order_id: str):

    product, _ = ORDERS[order_id]

    return {
        "product": product,
        "tracking_id": order_id
    }


def track_shipment(tracking_id: str):

    _, destination = ORDERS[tracking_id]

    return {
        "destination": destination
    }


def create_registry():

    registry = ToolRegistry()

    for function, argument in [
        (get_order, "order_id"),
        (track_shipment, "tracking_id")
    ]:

        registry.register(
            function=function,
            description=function.__name__,
            parameters={
                "type": "object",
                "properties": {
                    argument: {"type": "string"}
                },
                "required": [argument],
                "additionalProperties": False
            }
        )

    return registry


# 2. Simulated asynchronous LLM

class SimulatedProvider(AsyncBaseProvider):

    def __init__(self):

        self.active = 0
        self.peak = 0

    async def complete(self, messages, tools):

        self.active += 1
        self.peak = max(self.peak, self.active)

        try:

            # Simulate network latency

            await asyncio.sleep(0.2)

            order_id = messages[1]["content"]

            results = [
                json.loads(message["content"])
                for message in messages
                if message["role"] == "tool"
            ]

            if len(results) == 0:

                call = ToolCall(
                    id=f"{order_id}-order",
                    name="get_order",
                    arguments=json.dumps({
                        "order_id": order_id
                    })
                )

            elif len(results) == 1:

                call = ToolCall(
                    id=f"{order_id}-shipment",
                    name="track_shipment",
                    arguments=json.dumps({
                        "tracking_id": results[0]["tracking_id"]
                    })
                )

            else:

                return ModelResponse(
                    content=json.dumps({
                        "product": results[0]["product"],
                        "destination": results[1]["destination"]
                    }),
                    finish_reason="stop",
                    tool_calls=[]
                )

            return ModelResponse(
                content=None,
                finish_reason="tool_calls",
                tool_calls=[call]
            )

        finally:

            self.active -= 1


# 3. Execute an independent agent

async def run_session(order_id, gateway):

    failover = AsyncSessionFailoverProvider({
        "simulated": gateway
    })

    harness = AsyncHarness(
        provider=failover,
        registry=create_registry(),
        max_steps=5
    )

    product, destination = ORDERS[order_id]

    def verifier(output):

        return json.loads(output) == {
            "product": product,
            "destination": destination
        }

    result = await harness.run(
        task=order_id,
        instructions="Retrieve product and shipment destination.",
        verifier=verifier
    )

    return {
        "order_id": order_id,
        **result
    }


# 4. Compare execution modes

async def experiment(concurrent):

    provider = SimulatedProvider()

    limiter = AsyncSlidingWindowRateLimiter(
        max_requests=30,
        window_seconds=60
    )

    gateway = AsyncLLMGateway(
        provider=provider,
        rate_limiter=limiter,
        max_concurrency=2
    )

    start = time.perf_counter()

    if concurrent:

        results = await asyncio.gather(
            *[
                run_session(order_id, gateway)
                for order_id in ORDERS
            ]
        )

    else:

        results = []

        for order_id in ORDERS:

            result = await run_session(
                order_id,
                gateway
            )

            results.append(result)

    elapsed = time.perf_counter() - start

    metrics = gateway.get_metrics()

    assert len(results) == 5

    assert all(
        result["status"] == "verified"
        for result in results
    )

    assert metrics["successful_attempts"] == 15

    assert provider.peak == (
        2 if concurrent else 1
    )

    return {
        "mode": "concurrent" if concurrent else "sequential",
        "elapsed": elapsed,
        "peak_concurrency": provider.peak,
        "verified_sessions": len(results),
        "provider_requests": metrics["total_attempts"],
        "results": results
    }


# 5. Main experiment

async def main():

    sequential = await experiment(concurrent=False)

    concurrent = await experiment(concurrent=True)

    print("\n--- Sequential Execution ---")
    print(json.dumps(sequential, indent=4))

    print("\n--- Concurrent Execution ---")
    print(json.dumps(concurrent, indent=4))

    speedup = (
        sequential["elapsed"]
        / concurrent["elapsed"]
    )

    print(f"\nSpeedup: {speedup:.2f}x")

    print("\n[TEST] Concurrent agent execution passed")


if __name__ == "__main__":

    asyncio.run(main())
