
import asyncio
import json
import time

from sandbox.pool import AsyncSandboxPool


async def main():

    pool = AsyncSandboxPool(
        max_concurrency=2,
        max_queue_size=5
    )

    async def run_task(task_id):

        code = (
            "import time; "
            "time.sleep(1); "
            f"print({task_id} ** 2)"
        )

        result = await pool.execute(
            code,
            timeout=15
        )

        return {
            "task_id": task_id,
            "status": result.status,
            "output": result.stdout.strip(),
            "expected": str(task_id ** 2),
            "container": result.container_name
        }

    start = time.perf_counter()

    results = await asyncio.gather(
        *[
            run_task(i)
            for i in range(1, 6)
        ]
    )

    elapsed = time.perf_counter() - start

    print("\n--- Execution Results ---")

    print(json.dumps(
        results,
        indent=4
    ))

    print("\n--- Sandbox Pool Metrics ---")

    print(json.dumps(
        pool.snapshot(),
        indent=4
    ))

    print(f"\nTotal elapsed: {elapsed:.2f}s")

    assert len(results) == 5

    assert all(
        result["status"] == "success"
        and result["output"] == result["expected"]
        for result in results
    )

    assert len({
        result["container"]
        for result in results
    }) == 5

    assert pool.peak_active == 2
    assert pool.active == 0
    assert pool.admitted == 0
    assert pool.completed == 5

    print("\n[TEST] Sandbox pool passed")


if __name__ == "__main__":

    asyncio.run(main())
