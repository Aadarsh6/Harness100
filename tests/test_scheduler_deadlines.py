
import asyncio

import pytest

from runtime.scheduler import AsyncSessionScheduler


async def successful_job():

    return "Done"


# 1. Manual cancellation of a running agent

@pytest.mark.asyncio
async def test_running_job_cancellation():

    scheduler = AsyncSessionScheduler(1, 5)

    scheduler.start()

    started = asyncio.Event()
    cleaned_up = asyncio.Event()

    async def blocked_job():

        started.set()

        try:

            await asyncio.Event().wait()

        finally:

            cleaned_up.set()

    try:

        future = scheduler.submit(blocked_job)

        await asyncio.wait_for(
            started.wait(), timeout=1
        )

        future.cancel()

        with pytest.raises(asyncio.CancelledError):

            await future

        await asyncio.wait_for(
            cleaned_up.wait(), timeout=1
        )

        next_job = scheduler.submit(successful_job)

        assert await asyncio.wait_for(
            next_job, timeout=1
        ) == "Done"

    finally:

        await scheduler.close()


# 2. Running agent exceeds its deadline

@pytest.mark.asyncio
async def test_running_job_deadline():

    scheduler = AsyncSessionScheduler(1, 5)

    scheduler.start()

    cleaned_up = asyncio.Event()

    async def slow_job():

        try:

            await asyncio.sleep(10)

        finally:

            cleaned_up.set()

    try:

        future = scheduler.submit(
            slow_job,
            timeout=0.1
        )

        with pytest.raises(
            TimeoutError,
            match="Session deadline exceeded"
        ):

            await asyncio.wait_for(
                future, timeout=2
            )

        await asyncio.wait_for(
            cleaned_up.wait(), timeout=1
        )

        next_job = scheduler.submit(successful_job)

        assert await asyncio.wait_for(
            next_job, timeout=1
        ) == "Done"

    finally:

        await scheduler.close()


# 3. Deadline expires while agent is queued

@pytest.mark.asyncio
async def test_queued_job_deadline():

    scheduler = AsyncSessionScheduler(1, 5)

    scheduler.start()

    started = asyncio.Event()
    release = asyncio.Event()

    executed = False

    async def blocking_job():

        started.set()

        await release.wait()

        return "First done"

    async def queued_job():

        nonlocal executed

        executed = True

        return "Second done"

    try:

        first = scheduler.submit(blocking_job)

        await asyncio.wait_for(
            started.wait(), timeout=1
        )

        second = scheduler.submit(
            queued_job,
            timeout=0.1
        )

        with pytest.raises(
            TimeoutError,
            match="Session deadline exceeded"
        ):

            await asyncio.wait_for(
                second, timeout=2
            )

        assert executed is False

        release.set()

        assert await first == "First done"

        await scheduler.queue.join()

        assert executed is False

    finally:

        release.set()

        await scheduler.close()


# 4. Successful completion before deadline

@pytest.mark.asyncio
async def test_completion_before_deadline():

    scheduler = AsyncSessionScheduler(1, 5)

    scheduler.start()

    try:

        future = scheduler.submit(
            successful_job,
            timeout=1
        )

        assert await future == "Done"

        assert not future.cancelled()

    finally:

        await scheduler.close()


# 5. Invalid deadline configuration

@pytest.mark.asyncio
async def test_invalid_deadlines():

    scheduler = AsyncSessionScheduler(1, 5)

    scheduler.start()

    try:

        for timeout in [
            0,
            -1,
            float("inf"),
            float("nan"),
            True
        ]:

            with pytest.raises(ValueError):

                scheduler.submit(
                    successful_job,
                    timeout=timeout
                )

        assert scheduler.queue.qsize() == 0

    finally:

        await scheduler.close()
