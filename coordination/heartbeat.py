
import asyncio
import math


class LeaseLostError(Exception):
    pass


async def run_with_lease(
    manager,
    lease,
    operation,
    interval_seconds=1.0,
    renew_timeout=0.75
):

    if (
        not math.isfinite(interval_seconds)
        or not math.isfinite(renew_timeout)
        or interval_seconds <= 0
        or renew_timeout <= 0
        or interval_seconds + renew_timeout
        >= lease.ttl_ms / 1000
    ):
        raise ValueError("Invalid heartbeat configuration")

    async def renew_or_raise():

        try:

            renewed = await asyncio.wait_for(
                manager.renew(lease),
                timeout=renew_timeout
            )

        except Exception as error:

            raise LeaseLostError(
                "Lease renewal could not be confirmed"
            ) from error

        if not renewed:

            raise LeaseLostError(
                "Session lease ownership lost"
            )

    async def heartbeat():

        while True:

            await asyncio.sleep(interval_seconds)

            await renew_or_raise()

    # Confirm ownership before starting execution

    await renew_or_raise()

    execution_task = asyncio.create_task(
        operation()
    )

    heartbeat_task = asyncio.create_task(
        heartbeat()
    )

    try:

        done, _ = await asyncio.wait(
            {execution_task, heartbeat_task},
            return_when=asyncio.FIRST_COMPLETED
        )

        # Prioritize ownership loss

        if heartbeat_task in done:

            await heartbeat_task

            raise LeaseLostError(
                "Heartbeat stopped unexpectedly"
            )

        return await execution_task

    finally:

        # Stop both tasks when supervision ends

        for task in (execution_task, heartbeat_task):

            if not task.done():
                task.cancel()

        await asyncio.gather(
            execution_task,
            heartbeat_task,
            return_exceptions=True
        )
