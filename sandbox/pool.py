
import asyncio

from sandbox.docker_executor import AsyncDockerExecutor


class SandboxPoolFullError(Exception):
    pass


class AsyncSandboxPool:

    def __init__(
        self,
        executor=None,
        max_concurrency=3,
        max_queue_size=100
    ):

        if max_concurrency < 1:
            raise ValueError("Invalid concurrency")

        if max_queue_size < 0:
            raise ValueError("Invalid queue size")

        self.executor = (
            executor if executor is not None
            else AsyncDockerExecutor()
        )

        self.max_concurrency = max_concurrency
        self.max_queue_size = max_queue_size

        self.capacity = (
            max_concurrency + max_queue_size
        )

        self.semaphore = asyncio.Semaphore(
            max_concurrency
        )

        self.admitted = 0
        self.active = 0
        self.peak_active = 0

        self.completed = 0
        self.failed = 0
        self.cancelled = 0
        self.rejected = 0

        self.result_counts = {}

    async def execute(self, code, timeout=5):

        # 1. Bounded admission

        if self.admitted >= self.capacity:

            self.rejected += 1

            raise SandboxPoolFullError(
                "Sandbox pool is full"
            )

        self.admitted += 1

        try:

            # 2. Wait for an execution slot

            async with self.semaphore:

                self.active += 1

                self.peak_active = max(
                    self.peak_active,
                    self.active
                )

                try:

                    # 3. Execute inside a fresh container

                    result = await self.executor.execute(
                        code,
                        timeout=timeout
                    )

                    self.completed += 1

                    status = result.status

                    self.result_counts[status] = (
                        self.result_counts.get(status, 0)
                        + 1
                    )

                    return result

                finally:

                    self.active -= 1

        except asyncio.CancelledError:

            self.cancelled += 1

            raise

        except Exception:

            self.failed += 1

            raise

        finally:

            self.admitted -= 1

    def snapshot(self):

        return {
            "max_concurrency": self.max_concurrency,
            "max_queue_size": self.max_queue_size,
            "active_executions": self.active,
            "waiting_executions": (
                self.admitted - self.active
            ),
            "peak_active_executions": self.peak_active,
            "completed_executions": self.completed,
            "executor_errors": self.failed,
            "cancelled_executions": self.cancelled,
            "rejected_executions": self.rejected,
            "result_counts": self.result_counts.copy()
        }
