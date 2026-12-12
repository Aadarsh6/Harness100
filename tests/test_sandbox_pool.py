
import asyncio

import pytest

from sandbox.pool import (
    AsyncSandboxPool,
    SandboxPoolFullError
)

from sandbox.docker_executor import ExecutionResult


class MockExecutor:

    def __init__(self):

        self.active = 0
        self.peak = 0

        self.release = asyncio.Event()
        self.started = asyncio.Event()

    async def execute(self, code, timeout=5):

        self.active += 1

        self.peak = max(
            self.peak,
            self.active
        )

        self.started.set()

        try:

            await self.release.wait()

            if code == "error":

                raise RuntimeError(
                    "Executor failure"
                )

            return ExecutionResult(
                status="success",
                stdout=code,
                stderr="",
                exit_code=0,
                container_name="mock-container"
            )

        finally:

            self.active -= 1


# 1. Bounded concurrency

@pytest.mark.asyncio
async def test_bounded_concurrency():

    executor = MockExecutor()

    pool = AsyncSandboxPool(
        executor=executor,
        max_concurrency=2,
        max_queue_size=5
    )

    tasks = [
        asyncio.create_task(
            pool.execute(str(i))
        )
        for i in range(5)
    ]

    await asyncio.sleep(0)

    try:

        state = pool.snapshot()

        assert state["active_executions"] == 2
        assert state["waiting_executions"] == 3

    finally:

        executor.release.set()

        results = await asyncio.gather(*tasks)

    assert len(results) == 5
    assert executor.peak == 2
    assert pool.completed == 5
    assert pool.admitted == 0


# 2. Backpressure

@pytest.mark.asyncio
async def test_pool_full():

    executor = MockExecutor()

    pool = AsyncSandboxPool(
        executor=executor,
        max_concurrency=1,
        max_queue_size=0
    )

    task = asyncio.create_task(
        pool.execute("first")
    )

    await executor.started.wait()

    try:

        with pytest.raises(SandboxPoolFullError):

            await pool.execute("second")

        assert pool.rejected == 1

    finally:

        executor.release.set()

        await task

    assert pool.admitted == 0


# 3. Infrastructure failure releases slot

@pytest.mark.asyncio
async def test_executor_failure():

    executor = MockExecutor()

    executor.release.set()

    pool = AsyncSandboxPool(
        executor=executor,
        max_concurrency=1
    )

    with pytest.raises(RuntimeError):

        await pool.execute("error")

    result = await pool.execute("next")

    assert result.status == "success"
    assert pool.failed == 1
    assert pool.completed == 1
    assert pool.active == 0
    assert pool.admitted == 0


# 4. Cancellation while waiting

@pytest.mark.asyncio
async def test_waiting_cancellation():

    executor = MockExecutor()

    pool = AsyncSandboxPool(
        executor=executor,
        max_concurrency=1
    )

    first = asyncio.create_task(
        pool.execute("first")
    )

    await executor.started.wait()

    second = asyncio.create_task(
        pool.execute("second")
    )

    await asyncio.sleep(0)

    try:

        second.cancel()

        with pytest.raises(asyncio.CancelledError):

            await second

        assert pool.cancelled == 1
        assert pool.admitted == 1
        assert pool.active == 1

    finally:

        executor.release.set()

        await first

    assert pool.admitted == 0


# 5. Cancellation during execution

@pytest.mark.asyncio
async def test_active_cancellation():

    executor = MockExecutor()

    pool = AsyncSandboxPool(
        executor=executor,
        max_concurrency=1
    )

    task = asyncio.create_task(
        pool.execute("first")
    )

    await executor.started.wait()

    task.cancel()

    with pytest.raises(asyncio.CancelledError):

        await task

    assert pool.active == 0
    assert pool.admitted == 0
    assert pool.cancelled == 1
    assert executor.active == 0

    executor.release.set()

    result = await pool.execute("next")

    assert result.status == "success"


# 6. Invalid configuration

def test_invalid_configuration():

    with pytest.raises(ValueError):

        AsyncSandboxPool(
            max_concurrency=0
        )

    with pytest.raises(ValueError):

        AsyncSandboxPool(
            max_queue_size=-1
        )
