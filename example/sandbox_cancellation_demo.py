
import asyncio
import json
import time

from sandbox.pool import AsyncSandboxPool
from sandbox.docker_executor import AsyncDockerExecutor


async def list_containers(executor, running_only=False):

    args = ["ps"]

    if not running_only:
        args.append("-a")

    args.extend([
        "--filter",
        "label=managed-by=harness100",
        "--format",
        "{{.Names}}"
    ])

    exit_code, stdout, stderr = await executor._docker(
        *args
    )

    if exit_code != 0:
        raise RuntimeError(stderr)

    return stdout.splitlines()


async def wait_for_running_container(executor):

    while True:

        containers = await list_containers(
            executor,
            running_only=True
        )

        if containers:

            assert len(containers) == 1

            return containers[0]

        await asyncio.sleep(0.2)


async def main():

    executor = AsyncDockerExecutor()

    pool = AsyncSandboxPool(
        executor=executor,
        max_concurrency=1,
        max_queue_size=2
    )

    # 1. Verify clean starting environment

    assert not await list_containers(executor), (
        "Existing Harness100 containers found"
    )

    print("[PASS] Clean starting environment")

    # 2. Start long-running execution

    task = asyncio.create_task(
        pool.execute(
            "import time; time.sleep(60)",
            timeout=90
        )
    )

    try:

        # 3. Confirm Docker is actually running

        container = await asyncio.wait_for(
            wait_for_running_container(executor),
            timeout=20
        )

        assert not task.done()

        print("\nRunning container:", container)

        print("[PASS] Container is running")

        # 4. Cancel active execution

        print("\nCancelling sandbox execution...")

        start = time.perf_counter()

        task.cancel()

        try:

            await task

        except asyncio.CancelledError:

            print("[PASS] Cancellation propagated")

        else:

            raise AssertionError(
                "Expected CancelledError"
            )

        elapsed = time.perf_counter() - start

        print(
            f"Cancellation and cleanup: {elapsed:.2f}s"
        )

    finally:

        if not task.done():

            task.cancel()

            await asyncio.gather(
                task,
                return_exceptions=True
            )

    # 5. Verify container cleanup

    remaining = await list_containers(executor)

    assert remaining == [], remaining

    print("[PASS] Cancelled container removed")

    # 6. Verify pool resource recovery

    state = pool.snapshot()

    assert state["active_executions"] == 0
    assert state["waiting_executions"] == 0
    assert state["cancelled_executions"] == 1
    assert state["executor_errors"] == 0

    print("[PASS] Sandbox slot released")

    # 7. Execute another task through the same pool

    result = await pool.execute(
        "print(42)",
        timeout=10
    )

    assert result.status == "success"
    assert result.stdout.strip() == "42"

    print("[PASS] Sandbox pool remains usable")

    assert not await list_containers(executor)

    print("[PASS] Final container cleanup")

    print("\n--- Final Sandbox Metrics ---")

    print(json.dumps(
        pool.snapshot(),
        indent=4
    ))

    print("\n[TEST] Sandbox cancellation passed")


if __name__ == "__main__":

    asyncio.run(main())

