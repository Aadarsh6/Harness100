
import asyncio
import math

from dataclasses import dataclass
from typing import Callable, Coroutine, Any


class SchedulerFullError(Exception):
    pass


@dataclass
class SessionJob:

    factory: Callable[[], Coroutine[Any, Any, Any]]

    future: asyncio.Future

    task: asyncio.Task | None = None

    timer: asyncio.TimerHandle | None = None


class AsyncSessionScheduler:

    def __init__(
        self,
        max_workers=10,
        max_queue_size=100
    ):

        if max_workers < 1:
            raise ValueError("Invalid worker count")

        if max_queue_size < 1:
            raise ValueError("Invalid queue size")

        self.max_workers = max_workers

        self.queue = asyncio.Queue(
            maxsize=max_queue_size
        )

        self.workers = []

        self.state = "created"

        self.active = 0
        self.peak_active = 0

        self._shutdown_task = None

    def start(self):

        if self.state != "created":
            raise RuntimeError("Scheduler cannot start")

        asyncio.get_running_loop()

        self.state = "running"

        self.workers = [
            asyncio.create_task(self._worker())
            for _ in range(self.max_workers)
        ]

    def submit(self, factory, timeout=None):

        if self.state != "running":
            raise RuntimeError("Scheduler is not running")

        if timeout is not None:

            if (
                isinstance(timeout, bool)
                or not isinstance(timeout, (int, float))
                or not math.isfinite(timeout)
                or timeout <= 0
            ):
                raise ValueError(
                    "Timeout must be positive and finite"
                )

        loop = asyncio.get_running_loop()

        future = loop.create_future()

        job = SessionJob(
            factory=factory,
            future=future
        )

        try:

            self.queue.put_nowait(job)

        except asyncio.QueueFull:

            future.cancel()

            raise SchedulerFullError(
                "Session queue is full"
            ) from None

        # Handle completion and manual cancellation

        future.add_done_callback(
            lambda completed: self._on_future_done(job)
        )

        # Start deadline from submission time

        if timeout is not None:

            job.timer = loop.call_later(
                timeout,
                self._expire_job,
                job
            )

        return future

    def _on_future_done(self, job):

        if job.timer is not None:

            job.timer.cancel()

            job.timer = None

        if job.future.cancelled():

            self._cancel_running_task(job)

    def _cancel_running_task(self, job):

        if (
            job.task is not None
            and not job.task.done()
        ):

            job.task.cancel()

    def _expire_job(self, job):

        if job.future.done():
            return

        job.future.set_exception(
            TimeoutError("Session deadline exceeded")
        )

        self._cancel_running_task(job)

    async def _worker(self):

        while True:

            job = await self.queue.get()

            try:

                # Skip cancelled or expired jobs

                if job.future.done():
                    continue

                self.active += 1

                self.peak_active = max(
                    self.peak_active,
                    self.active
                )

                try:

                    job.task = asyncio.create_task(
                        job.factory()
                    )

                    result = await job.task

                except asyncio.CancelledError:

                    if not job.future.done():

                        job.future.cancel()

                    if asyncio.current_task().cancelling():

                        raise

                except Exception as error:

                    if not job.future.done():

                        job.future.set_exception(error)

                else:

                    if not job.future.done():

                        job.future.set_result(result)

                finally:

                    job.task = None

                    self.active -= 1

            finally:

                self.queue.task_done()

    def snapshot(self):

        return {
            "state": self.state,
            "max_workers": self.max_workers,
            "max_queue_size": self.queue.maxsize,
            "queued_sessions": self.queue.qsize(),
            "active_sessions": self.active,
            "peak_active_sessions": self.peak_active
        }

    async def _shutdown(self):

        await self.queue.join()

        for worker in self.workers:

            worker.cancel()

        await asyncio.gather(
            *self.workers,
            return_exceptions=True
        )

        self.state = "closed"

    async def close(self):

        if self.state == "closed":
            return

        if self._shutdown_task is None:

            self.state = "closing"

            self._shutdown_task = asyncio.create_task(
                self._shutdown()
            )

        await asyncio.shield(self._shutdown_task)
