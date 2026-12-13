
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
