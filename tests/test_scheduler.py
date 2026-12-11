
import asyncio

import pytest

from runtime.scheduler import (
    AsyncSessionScheduler,
    SchedulerFullError
)


async def successful_job():

    return "Done"


@pytest.mark.asyncio
async def test_scheduler_result():

    scheduler = AsyncSessionScheduler(2, 5)

    scheduler.start()

    try:

        future = scheduler.submit(successful_job)

        assert await asyncio.wait_for(
            future, timeout=1
        ) == "Done"

    finally:

        await scheduler.close()


@pytest.mark.asyncio
async def test_bounded_workers():

    scheduler = AsyncSessionScheduler(2, 5)

    scheduler.start()

    started = asyncio.Event()
    release = asyncio.Event()

    active = 0
    peak = 0

    async def job():

        nonlocal active, peak

        active += 1
        peak = max(peak, active)

        if active == 2:
            started.set()

        try:

            await release.wait()

            return "Done"

        finally:

            active -= 1

    try:

        futures = [
            scheduler.submit(job)
            for _ in range(5)
        ]

        await asyncio.wait_for(
            started.wait(), timeout=1
        )

        state = scheduler.snapshot()

        assert state["active_sessions"] == 2

        assert state["queued_sessions"] == 3

        release.set()

        results = await asyncio.wait_for(
            asyncio.gather(*futures),
            timeout=1
        )

        assert results == ["Done"] * 5

        assert peak == 2

        assert scheduler.peak_active == 2

    finally:

        release.set()

        await scheduler.close()


@pytest.mark.asyncio
async def test_queue_full():

    scheduler = AsyncSessionScheduler(1, 1)

    scheduler.start()

    try:

        first = scheduler.submit(successful_job)

        with pytest.raises(SchedulerFullError):

            scheduler.submit(successful_job)

        assert await first == "Done"

    finally:

        await scheduler.close()


@pytest.mark.asyncio
async def test_job_failure_isolation():

    scheduler = AsyncSessionScheduler(1, 5)

    scheduler.start()

    async def broken_job():

        raise RuntimeError("Agent failed")

    try:

        failed = scheduler.submit(broken_job)

        successful = scheduler.submit(successful_job)

        with pytest.raises(RuntimeError):

            await failed

        assert await successful == "Done"

    finally:

        await scheduler.close()


@pytest.mark.asyncio
async def test_cancelled_queued_job():

    scheduler = AsyncSessionScheduler(1, 5)

    scheduler.start()

    executed = False

    async def job():

        nonlocal executed

        executed = True

    try:

        future = scheduler.submit(job)

        future.cancel()

        await scheduler.queue.join()

        assert future.cancelled()

        assert executed is False

    finally:

        await scheduler.close()


@pytest.mark.asyncio
async def test_job_cancellation_isolation():

    scheduler = AsyncSessionScheduler(1, 5)

    scheduler.start()

    async def cancelled_job():

        raise asyncio.CancelledError

    try:

        first = scheduler.submit(cancelled_job)

        second = scheduler.submit(successful_job)

        with pytest.raises(asyncio.CancelledError):

            await first

        assert await second == "Done"

    finally:

        await scheduler.close()


@pytest.mark.asyncio
async def test_graceful_shutdown():

    scheduler = AsyncSessionScheduler(2, 5)

    scheduler.start()

    futures = [
        scheduler.submit(successful_job)
        for _ in range(5)
    ]

    await asyncio.wait_for(
        scheduler.close(),
        timeout=1
    )

    assert all(
        future.result() == "Done"
        for future in futures
    )

    assert scheduler.state == "closed"

    assert all(
        worker.done()
        for worker in scheduler.workers
    )

    with pytest.raises(RuntimeError):

        scheduler.submit(successful_job)

    # Repeated close is safe

    await scheduler.close()


@pytest.mark.asyncio
async def test_submit_before_start():

    scheduler = AsyncSessionScheduler()

    with pytest.raises(RuntimeError):

        scheduler.submit(successful_job)

    await scheduler.close()


@pytest.mark.asyncio
async def test_duplicate_start():

    scheduler = AsyncSessionScheduler()

    scheduler.start()

    try:

        with pytest.raises(RuntimeError):

            scheduler.start()

    finally:

        await scheduler.close()


def test_invalid_configuration():

    with pytest.raises(ValueError):

        AsyncSessionScheduler(max_workers=0)

    with pytest.raises(ValueError):

        AsyncSessionScheduler(max_queue_size=0)
