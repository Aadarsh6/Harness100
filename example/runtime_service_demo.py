
import asyncio
import json

from uuid import UUID, uuid4

from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue
from coordination.lease import RedisLeaseManager

from persistence.database import database_pool
from persistence.session_repository import SessionRepository

from gateway.async_gateway import AsyncLLMGateway

from sandbox.pool import AsyncSandboxPool

from runtime.service import HarnessRuntime

from example.sandbox_harness_demo import (
    SimulatedProvider,
    create_registry,
    verify
)


async def main():

    async with (
        database_pool() as db_pool,
        redis_client() as redis
    ):

        repository = SessionRepository(db_pool)

        namespace = f"harness100:demo:{uuid4().hex}"

        queue = RedisJobQueue(
            redis,
            stream=f"{namespace}:jobs"
        )

        leases = RedisLeaseManager(
            redis,
            prefix=f"{namespace}:lease"
        )

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        gateway = AsyncLLMGateway(
            provider=SimulatedProvider(),
            max_concurrency=2
        )

        runtime = HarnessRuntime(
            repository=repository,
            queue=queue,
            lease_manager=leases,
            gateways={"simulated": gateway},
            sandbox_pool=sandbox_pool,
            registry_factory=lambda: create_registry(
                sandbox_pool
            ),
            verifier=verify,
            worker_count=2,
            reconcile_interval=0.5
        )

        session_ids = []

        # This demonstration requires an exclusive
        # development database with no other unfinished
        # managed sessions.

        existing = (
            await repository.list_recoverable_session_ids(
                limit=1
            )
        )

        if existing:

            raise RuntimeError(
                "Use an isolated development database"
            )

        try:

            await runtime.start()

            state = await runtime.snapshot()

            assert state["running_workers"] == 2
            assert state["reconciler_running"]

            print("[PASS] Runtime services started")

            async def wait_for_completion(session_id):

                while True:

                    stored = await runtime.get_session(
                        session_id
                    )

                    if stored["status"] in {
                        "failed", "cancelled"
                    }:

                        raise AssertionError(stored)

                    if (
                        stored["status"] == "completed"
                        and (
                            await queue.snapshot()
                        )["pending_jobs"] == 0
                    ):

                        return stored

                    await asyncio.sleep(0.1)

            # 1. Normal session submission

            submitted = await runtime.submit(
                task="Calculate sum from 0 to 100",
                instructions="Use calculate_sum tool",
                max_steps=5
            )

            session_id = UUID(submitted["session_id"])

            session_ids.append(session_id)

            print("[PASS] Session submitted through runtime")

            completed = await asyncio.wait_for(
                wait_for_completion(session_id),
                timeout=60
            )

            assert completed["result"]["status"] == "verified"

            assert json.loads(
                completed["result"]["output"]
            ) == {"sum": 5050}

            print("[PASS] Submitted session completed")

            # 2. Simulate missing job publication

            missing = await repository.create_session(
                task="Calculate sum from 0 to 100",
                instructions="Use calculate_sum tool",
                max_steps=5
            )

            missing_id = missing["session_id"]

            session_ids.append(missing_id)

            print("[FAULT] Session created without publication")

            # Runtime reconciler should discover it

            repaired = await asyncio.wait_for(
                wait_for_completion(missing_id),
                timeout=60
            )

            assert repaired["result"]["status"] == "verified"

            assert json.loads(
                repaired["result"]["output"]
            ) == {"sum": 5050}

            print("[PASS] Missing job automatically repaired")

            print("[PASS] Repaired session executed successfully")

            # 3. Verify shared resource metrics

            state = await runtime.snapshot()

            assert state["queue"]["pending_jobs"] == 0
            assert sandbox_pool.completed == 2

            assert gateway.get_metrics()[
                "total_attempts"
            ] == 4

            print("[PASS] Shared runtime metrics verified")

            print("\n--- Runtime Metrics ---")

            print(json.dumps(state, indent=4))

            # 4. Graceful shutdown

            await runtime.close()

            assert runtime.state == "closed"

            assert all(
                task.done()
                for task in runtime.tasks
            )

            print("[PASS] Runtime shutdown completed")

        finally:

            try:

                await runtime.close()

            finally:

                await redis.delete(
                    queue.stream,
                    queue.index_key
                )

                for session_id in session_ids:

                    await redis.delete(
                        leases.key(session_id)
                    )

                    await db_pool.execute(
                        """
                        DELETE FROM sessions
                        WHERE session_id = $1
                        """,
                        session_id
                    )

    print("[PASS] Demonstration resources cleaned up")

    print("\n[TEST] Runtime service passed")


if __name__ == "__main__":

    asyncio.run(main())
