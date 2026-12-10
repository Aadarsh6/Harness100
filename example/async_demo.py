
import asyncio
import time


TASK_COUNT = 5
IO_DELAY = 1
CONCURRENCY_LIMIT = 2


# ==========================================
# Synchronous operation
# ==========================================

def sync_request(task_id):

    print(f"[SYNC] Task {task_id} started")

    time.sleep(IO_DELAY)

    print(f"[SYNC] Task {task_id} completed")

    return task_id


# ==========================================
# Asynchronous operation
# ==========================================

async def async_request(task_id):

    print(f"[ASYNC] Task {task_id} started")

    await asyncio.sleep(IO_DELAY)

    print(f"[ASYNC] Task {task_id} completed")

    return task_id


# ==========================================
# Experiment 1: Sequential execution
# ==========================================

def run_sequential():

    start = time.perf_counter()

    results = []

    for task_id in range(TASK_COUNT):

        result = sync_request(task_id)

        results.append(result)

    elapsed = time.perf_counter() - start

    return results, elapsed


# ==========================================
# Experiment 2: Concurrent execution
# ==========================================

async def run_concurrent():

    start = time.perf_counter()

    tasks = [
        async_request(task_id)
        for task_id in range(TASK_COUNT)
    ]

    results = await asyncio.gather(*tasks)

    elapsed = time.perf_counter() - start

    return results, elapsed


# ==========================================
# Experiment 3: Bounded concurrency
# ==========================================

async def run_bounded():

    semaphore = asyncio.Semaphore(
        CONCURRENCY_LIMIT
    )

    async def bounded_request(task_id):

        async with semaphore:

            return await async_request(task_id)

    start = time.perf_counter()

    tasks = [
        bounded_request(task_id)
        for task_id in range(TASK_COUNT)
    ]

    results = await asyncio.gather(*tasks)

    elapsed = time.perf_counter() - start

    return results, elapsed


# ==========================================
# Entry point
# ==========================================

if __name__ == "__main__":

    print("\n--- Sequential Execution ---")

    sync_results, sync_time = run_sequential()

    print("\n--- Concurrent Execution ---")

    async_results, async_time = asyncio.run(
        run_concurrent()
    )

    print("\n--- Bounded Concurrent Execution ---")

    bounded_results, bounded_time = asyncio.run(
        run_bounded()
    )

    expected = list(range(TASK_COUNT))

    assert sync_results == expected

    assert async_results == expected

    assert bounded_results == expected

    print("\n--- Performance Comparison ---")

    print(f"Tasks: {TASK_COUNT}")

    print(
        f"Sequential: {sync_time:.2f}s"
    )

    print(
        f"Concurrent: {async_time:.2f}s"
    )

    print(
        f"Bounded concurrent: {bounded_time:.2f}s"
    )

    print(
        f"Concurrent speedup: "
        f"{sync_time / async_time:.2f}x"
    )

    print(
        f"Bounded speedup: "
        f"{sync_time / bounded_time:.2f}x"
    )

    print("\n[TEST] All tasks completed successfully")
