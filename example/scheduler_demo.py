
import asyncio
import json
import time

from runtime.scheduler import AsyncSessionScheduler

from gateway.async_gateway import AsyncLLMGateway

from gateway.async_rate_limiter import (
    AsyncSlidingWindowRateLimiter
)

from example.concurrent_agents_demo import (
    ORDERS,
    SimulatedProvider,
    run_session
)


async def main():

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

    scheduler = AsyncSessionScheduler(
        max_workers=3,
        max_queue_size=5
    )

    scheduler.start()

    start = time.perf_counter()

    try:

        futures = []

        for order_id in ORDERS:

            future = scheduler.submit(
                lambda oid=order_id: run_session( 
                    oid,
                    gateway
                )
            )
#  ""lambda"" - The default argument captures the current order ID. Without it, Python's late binding could cause all queued functions to use the final order ID in the loop.

            futures.append(future)

        print("\n--- Initial Scheduler State ---")

        print(json.dumps(
            scheduler.snapshot(),
            indent=4
        ))

        results = await asyncio.gather(*futures)

    finally:

        await scheduler.close()

    elapsed = time.perf_counter() - start

    print("\n--- Agent Results ---")

    print(json.dumps(results, indent=4))

    print("\n--- Final Scheduler State ---")

    print(json.dumps(
        scheduler.snapshot(),
        indent=4
    ))

    print("\n--- Gateway Metrics ---")

    print(json.dumps(
        gateway.get_metrics(),
        indent=4
    ))

    print("\n--- Summary ---")

    print("Sessions:", len(results))

    print(
        "Peak active agents:",
        scheduler.peak_active
    )

    print(
        "Peak provider concurrency:",
        provider.peak
    )

    print(f"Total elapsed: {elapsed:.2f}s")

    assert len(results) == 5

    assert all(
        result["status"] == "verified"
        for result in results
    )

    assert scheduler.peak_active == 3

    assert provider.peak == 2

    assert scheduler.state == "closed"

    assert scheduler.snapshot()["queued_sessions"] == 0

    print("\n[TEST] Session scheduler passed")


if __name__ == "__main__":

    asyncio.run(main())
