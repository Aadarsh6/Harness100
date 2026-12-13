import asyncio
import math



class QueueReconciler:

    def __init__(self, repository, queue):

        self.repository = repository

        self.queue = queue

    async def reconcile_session(self, session_id):

        session = await self.repository.get_session(
            session_id
        )

        if session is None:
            return None

        eligible = (
            session["status"] == "queued"
            or (
                session["status"] == "running"
                and session["fencing_token"] > 0
            )
        )

        if not eligible:
            return None

        if (
            session["completed_steps"]
            >= session["max_steps"]
        ):
            return None

        # Restore consumer group if necessary

        await self.queue.initialize()

        # Reuse existing job or repair missing job

        return await self.queue.publish_once(
            session_id
        )


    async def run_forever(
        self,
        stop_event,
        interval_seconds=5.0,
        batch_size=100,
        error_backoff=2.0
    ):

        if (
            not math.isfinite(interval_seconds)
            or not math.isfinite(error_backoff)
            or interval_seconds <= 0
            or error_backoff <= 0
            or type(batch_size) is not int
            or not 1 <= batch_size <= 1000
        ):
            raise ValueError("Invalid reconciliation configuration")

        cursor = None

        async def pause(seconds):

            try:

                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=seconds
                )

            except TimeoutError:
                pass

        print("[RECONCILER] Started")

        try:

            while not stop_event.is_set():

                try:

                    result = await self.reconcile_page(
                        after=cursor,
                        limit=batch_size
                    )

                    if result["created"]:

                        print(
                            "[RECONCILER] Repaired jobs:",
                            result["created"]
                        )

                    cursor = result["next_cursor"]

                    if cursor is None:

                        # Completed one full scan
                        await pause(interval_seconds)

                    else:

                        # Continue scanning remaining pages
                        await pause(0.05)

                except Exception as error:

                    print(
                        "[RECONCILER ERROR]",
                        type(error).__name__
                    )

                    await pause(error_backoff)

        finally:

            print("[RECONCILER] Stopped")



    async def reconcile_page(
        self,
        after=None,
        limit=100
    ):

        session_ids = (
            await self.repository
            .list_recoverable_session_ids(
                after=after,
                limit=limit
            )
        )

        created = 0
        existing = 0
        skipped = 0

        for session_id in session_ids:

            result = await self.reconcile_session(
                session_id
            )

            if result is None:
                skipped += 1
                continue

            _, was_created = result

            if was_created:
                created += 1
            else:
                existing += 1

        return {
            "scanned": len(session_ids),
            "created": created,
            "existing": existing,
            "skipped": skipped,
            "next_cursor": (
                session_ids[-1]
                if len(session_ids) == limit
                else None
            )
        }
