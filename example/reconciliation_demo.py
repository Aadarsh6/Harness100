
import asyncio
import json

from uuid import uuid4

from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue
from coordination.reconciler import QueueReconciler

from persistence.database import database_pool
from persistence.session_repository import SessionRepository


async def main():

    async with (
        database_pool() as db_pool,
        redis_client() as redis
    ):

        repository = SessionRepository(db_pool)

        queue = RedisJobQueue(
            redis,
            stream=f"harness100:demo:jobs:{uuid4().hex}"
        )

        reconciler = QueueReconciler(
            repository,
            queue
        )

        session_ids = []

        async def create_session():

            session = await repository.create_session(
                task="Reconciliation test",
                instructions="Use available tools",
                max_steps=5
            )

            session_ids.append(
                session["session_id"]
            )

            return session

        try:

            # 1. Simulate PostgreSQL commit without Redis publication

            queued = await create_session()

            queued_id = queued["session_id"]

            assert await redis.xlen(queue.stream) == 0

            print("[FAULT] Session committed without Redis job")

            message_id, created = (
                await reconciler.reconcile_session(
                    queued_id
                )
            )

            assert created

            print("[PASS] Missing job repaired")

            # 2. Repeated reconciliation

            results = await asyncio.gather(
                *[
                    reconciler.reconcile_session(queued_id)
                    for _ in range(5)
                ]
            )

            assert all(
                result == (message_id, False)
                for result in results
            )

            assert await redis.xlen(queue.stream) == 1

            print("[PASS] Concurrent reconciliation avoided duplicates")

            # 3. Simulate missing stream entry

            assert await redis.xdel(
                queue.stream,
                message_id
            ) == 1

            print("[FAULT] Original stream entry deleted")

            replacement_id, created = (
                await reconciler.reconcile_session(
                    queued_id
                )
            )

            assert created
            assert replacement_id != message_id

            print("[PASS] Deleted stream entry repaired")

            # 4. Create a managed running session

            running = await create_session()

            running_id = running["session_id"]

            claimed = await repository.claim_execution(
                running_id,
                expected_version=0
            )

            assert claimed["fencing_token"] == 1

            _, created = await reconciler.reconcile_session(
                running_id
            )

            assert created

            print("[PASS] Managed running session job repaired")

            # 5. Exclude terminal sessions

            terminal = await create_session()

            terminal_id = terminal["session_id"]

            await repository.cancel_session(
                terminal_id,
                expected_version=0
            )

            assert (
                await reconciler.reconcile_session(
                    terminal_id
                )
                is None
            )

            print("[PASS] Terminal session excluded")

            # 6. Exclude unmanaged legacy execution

            legacy = await create_session()

            legacy_id = legacy["session_id"]

            await repository.start_session(
                legacy_id,
                expected_version=0
            )

            assert (
                await reconciler.reconcile_session(
                    legacy_id
                )
                is None
            )

            print("[PASS] Legacy execution excluded")

            # 7. Simulate complete stream loss

            await redis.delete(queue.stream)

            print("[FAULT] Redis stream lost")

            results = await asyncio.gather(
                reconciler.reconcile_session(queued_id),
                reconciler.reconcile_session(running_id)
            )

            assert all(
                created
                for _, created in results
            )

            assert await redis.xlen(queue.stream) == 2

            print("[PASS] Stream and consumer group restored")

            # 8. Verify repaired jobs are deliverable

            jobs = await queue.receive(
                "test-worker",
                count=2,
                block_ms=0
            )

            assert {
                job.session_id
                for job in jobs
            } == {
                queued_id,
                running_id
            }

            print("[PASS] Repaired jobs delivered successfully")

            # 9. Read-only pagination verification

            eligible_ids = set()

            cursor = None

            while True:

                batch = (
                    await repository
                    .list_recoverable_session_ids(
                        after=cursor,
                        limit=2
                    )
                )

                eligible_ids.update(batch)

                if len(batch) < 2:
                    break

                cursor = batch[-1]

            assert queued_id in eligible_ids
            assert running_id in eligible_ids
            assert terminal_id not in eligible_ids
            assert legacy_id not in eligible_ids

            print("[PASS] Recoverable session pagination verified")

            print("\n--- Reconciliation Summary ---")

            print(json.dumps({
                "missing_job_repaired": True,
                "concurrent_duplicates_prevented": True,
                "deleted_entry_repaired": True,
                "stream_restored": True,
                "eligible_jobs_delivered": len(jobs)
            }, indent=4))

        finally:

            await redis.delete(
                queue.stream,
                queue.index_key
            )

            for session_id in session_ids:

                await db_pool.execute(
                    """
                    DELETE FROM sessions
                    WHERE session_id = $1
                    """,
                    session_id
                )

    print("[PASS] Demonstration resources cleaned up")

    print("\n[TEST] Queue reconciliation passed")


if __name__ == "__main__":

    asyncio.run(main())
