
import asyncio
import argparse
import json
import math
import time
import tracemalloc
import statistics

from runtime.scheduler import AsyncSessionScheduler

from gateway.async_gateway import AsyncLLMGateway
from gateway.async_rate_limiter import AsyncSlidingWindowRateLimiter

from example.concurrent_agents_demo import (
    ORDERS,
    SimulatedProvider,
    run_session
)


TOTAL_SESSIONS = 100
MAX_PROVIDER_CONCURRENCY = 5


# 1. Generate independent tasks

def generate_orders():

    return {
        str(1000 + i): (
            f"Product-{1000 + i}",
            f"Destination-{1000 + i}"
        )
        for i in range(TOTAL_SESSIONS)
    }


# 2. Measure individual session latency

async def measured_session(
    order_id,
    gateway,
    submitted_at
):

    started_at = time.perf_counter()

    result = await run_session(
        order_id,
        gateway
    )

    completed_at = time.perf_counter()

    return {
        **result,
        "queue_wait_seconds": (
            started_at - submitted_at
        ),
        "execution_seconds": (
            completed_at - started_at
        ),
        "total_seconds": (
            completed_at - submitted_at
        )
    }


# 3. Calculate percentile

def percentile(values, percentage):

    ordered = sorted(values)

    index = math.ceil(
        percentage / 100 * len(ordered)
    ) - 1

    return ordered[index]


# 4. Run stress test

async def main(max_workers):

    test_orders = generate_orders()

    original_orders = ORDERS.copy()

    ORDERS.update(test_orders)

    tracemalloc.start()

    provider = SimulatedProvider()

    limiter = AsyncSlidingWindowRateLimiter(
        max_requests=300,
        window_seconds=60
    )

    gateway = AsyncLLMGateway(
        provider=provider,
        rate_limiter=limiter,
        max_concurrency=MAX_PROVIDER_CONCURRENCY
    )

    scheduler = AsyncSessionScheduler(
        max_workers=max_workers,
        max_queue_size=TOTAL_SESSIONS
    )

    scheduler.start()

    start = time.perf_counter()

    try:

        futures = []

        for order_id in test_orders:

            submitted_at = time.perf_counter()

            future = scheduler.submit(
                lambda oid=order_id, ts=submitted_at:
                    measured_session(
                        oid,
                        gateway,
                        ts
                    ),
                timeout=120
            )

            futures.append(future)

        print("\n--- Initial Scheduler State ---")

        print(json.dumps(
            scheduler.snapshot(),
            indent=4
        ))

        results = await asyncio.gather(
            *futures,
            return_exceptions=True
        )

    finally:

        await scheduler.close()

        ORDERS.clear()
        ORDERS.update(original_orders)

        current_memory, peak_memory = (
            tracemalloc.get_traced_memory()
        )

        tracemalloc.stop()

    elapsed = time.perf_counter() - start

    # 5. Validate results

    verified = []

    failures = []

    for order_id, result in zip(
        test_orders,
        results
    ):

        if isinstance(result, BaseException):

            failures.append({
                "order_id": order_id,
                "error": repr(result)
            })

            continue

        product, destination = test_orders[order_id]

        expected = {
            "product": product,
            "destination": destination
        }

        try:

            valid = (
                result["status"] == "verified"
                and result["order_id"] == order_id
                and json.loads(result["output"]) == expected
            )

        except (ValueError, TypeError, KeyError):

            valid = False

        if valid:

            verified.append(result)

        else:

            failures.append(result)

    # 6. Performance metrics

    metrics = gateway.get_metrics()

    summary = {
        "submitted_sessions": TOTAL_SESSIONS,
        "verified_sessions": len(verified),
        "failed_sessions": len(failures),
        "verification_rate_percent": (
            len(verified) / TOTAL_SESSIONS * 100
        ),
        "elapsed_seconds": round(elapsed, 3),
        "verified_sessions_per_second": round(
            len(verified) / elapsed, 2
        ),
        "peak_active_sessions": scheduler.peak_active,
        "peak_provider_concurrency": provider.peak,
        "provider_requests": metrics["total_attempts"],
        "provider_failures": metrics["failed_attempts"],
        "provider_retries": metrics["retries"],
        "peak_traced_memory_mib": round(
            peak_memory / 1024 ** 2, 3
        ),
        "current_traced_memory_mib": round(
            current_memory / 1024 ** 2, 3
        )
    }

    if verified:

        latencies = [
            result["total_seconds"]
            for result in verified
        ]

        queue_waits = [
            result["queue_wait_seconds"]
            for result in verified
        ]

        summary.update({
            "average_session_latency_seconds": round(
                statistics.mean(latencies), 3
            ),
            "p50_latency_seconds": round(
                statistics.median(latencies), 3
            ),
            "p95_latency_seconds": round(
                percentile(latencies, 95), 3
            ),
            "p99_latency_seconds": round(
                percentile(latencies, 99), 3
            ),
            "average_queue_wait_seconds": round(
                statistics.mean(queue_waits), 3
            )
        })

    print("\n--- Final Scheduler State ---")

    print(json.dumps(
        scheduler.snapshot(),
        indent=4
    ))

    print("\n--- Gateway Metrics ---")

    print(json.dumps(metrics, indent=4))

    print("\n--- Stress Test Summary ---")

    print(json.dumps(summary, indent=4))

    if failures:

        print("\n--- Failed Sessions ---")

        print(json.dumps(
            failures[:5],
            indent=4
        ))

    # 7. Verify runtime correctness

    assert len(results) == TOTAL_SESSIONS

    assert len(verified) == TOTAL_SESSIONS

    assert len(failures) == 0

    assert scheduler.peak_active == max_workers

    assert provider.peak == MAX_PROVIDER_CONCURRENCY

    assert metrics["total_attempts"] == 300

    assert metrics["successful_attempts"] == 300

    assert metrics["failed_attempts"] == 0

    assert scheduler.state == "closed"

    assert scheduler.snapshot()["queued_sessions"] == 0

    assert scheduler.snapshot()["active_sessions"] == 0

    print("\n[TEST] 100-session stress test passed")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--workers",
        type=int,
        choices=[10, 100],
        default=10
    )

    args = parser.parse_args()

    asyncio.run(main(args.workers))
