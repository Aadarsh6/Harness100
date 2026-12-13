
import asyncio
import json

from uuid import uuid4

from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue
from coordination.lease import RedisLeaseManager

from persistence.database import database_pool
from persistence.session_repository import SessionRepository

from gateway.async_gateway import AsyncLLMGateway

from runtime.worker import PersistentWorker

from sandbox.pool import AsyncSandboxPool

from example.sandbox_harness_demo import (
    SimulatedProvider,
    create_registry,
    verify
)

from example.session_recovery_demo import InterruptedProvider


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

        await queue.initialize()

        session = await repository.create_session(
            task="Calculate sum from 0 to 100",
            instructions="Use calculate_sum tool",
            max_steps=5
        )

        session_id = session["session_id"]

        try:

            # 1. Create two independent workers

            pool_a = AsyncSandboxPool(
                max_concurrency=2,
                max_queue_size=5
            )

            pool_b = AsyncSandboxPool(
                max_concurrency=2,
                max_queue_size=5
            )

            gateway_a = AsyncLLMGateway(
                provider=InterruptedProvider()
            )

            gateway_b = AsyncLLMGateway(
                provider=SimulatedProvider()
            )

            worker_a = PersistentWorker(
                worker_id="worker-a",
                queue=queue,
                lease_manager=leases,
                repository=repository,
                gateways={"simulated": gateway_a},
                registry_factory=lambda: create_registry(pool_a),
                verifier=verify
            )

            worker_b = PersistentWorker(
                worker_id="worker-b",
                queue=queue,
                lease_manager=leases,
                repository=repository,
                gateways={"simulated": gateway_b},
                registry_factory=lambda: create_registry(pool_b),
                verifier=verify
            )

            # 2. Publish and receive persistent session

            message_id = await queue.publish(session_id)

            jobs = await queue.receive("worker-a")

            assert len(jobs) == 1

            job = jobs[0]

            assert job.message_id == message_id
            assert job.session_id == session_id

            print("[PASS] Persistent session delivered")

            # 3. Test competing lease protection

            blocker = await leases.acquire(
                session_id,
                "competing-worker"
            )

            assert blocker is not None

            assert await worker_a.process(job) == "busy"

            assert await leases.release(blocker)

            state = await queue.snapshot()

            assert state["pending_jobs"] == 1

            print("[PASS] Busy session not acknowledged")

            # 4. Interrupt original worker

            try:

                await worker_a.process(job)

            except asyncio.CancelledError:

                print("[PASS] Original worker interrupted")

            else:

                raise AssertionError(
                    "Expected interruption"
                )

            checkpoint = await repository.get_session(
                session_id
            )

            assert checkpoint["status"] == "running"
            assert checkpoint["completed_steps"] == 1
            assert checkpoint["fencing_token"] == 1
            assert checkpoint["version"] == 2

            assert pool_a.completed == 1

            state = await queue.snapshot()

            assert state["pending_jobs"] == 1

            print("[PASS] Checkpoint preserved")
            print("[PASS] Interrupted job remains pending")

            assert not await redis.exists(
                leases.key(session_id)
            )

            print("[PASS] Original execution lease released")

            # 5. Reclaim abandoned job

            async def reclaim():

                cursor = "0-0"

                while True:

                    batch = await queue.reclaim(
                        consumer="worker-b",
                        min_idle_ms=1000,
                        cursor=cursor
                    )

                    assert not batch.deleted_ids

                    if batch.jobs:
                        return batch.jobs[0]

                    cursor = batch.next_cursor

                    if cursor == "0-0":
                        await asyncio.sleep(0.1)

            recovered_job = await asyncio.wait_for(
                reclaim(),
                timeout=10
            )

            assert recovered_job == job

            print("[PASS] Worker B reclaimed original job")

            # 6. Resume execution

            outcome = await worker_b.process(
                recovered_job
            )

            assert outcome == "acknowledged"

            completed = await repository.get_session(
                session_id
            )

            assert completed["status"] == "completed"
            assert completed["fencing_token"] == 2
            assert completed["version"] == 4
            assert completed["completed_steps"] == 2

            assert completed["result"]["status"] == "verified"

            assert json.loads(
                completed["result"]["output"]
            ) == {"sum": 5050}

            assert (
                completed["messages"][:-1]
                == checkpoint["messages"]
            )

            assert pool_b.completed == 0

            assert gateway_b.get_metrics()[
                "total_attempts"
            ] == 1

            print("[PASS] Worker B resumed committed state")
            print("[PASS] Docker computation not repeated")
            print("[PASS] Final result committed and acknowledged")

            # 7. Publish duplicate job

            duplicate_id = await queue.publish(
                session_id
            )

            assert duplicate_id != message_id

            duplicate = (
                await queue.receive("worker-b")
            )[0]

            assert duplicate.message_id == duplicate_id
            assert duplicate.session_id == session_id

            assert await worker_b.process(
                duplicate
            ) == "acknowledged"

            # Duplicate delivery must not modify session

            assert await repository.get_session(
                session_id
            ) == completed

            assert pool_b.completed == 0

            assert gateway_b.get_metrics()[
                "total_attempts"
            ] == 1

            print("[PASS] Duplicate job safely acknowledged")
            print("[PASS] No duplicate agent execution")

            # 8. Verify final state

            queue_state = await queue.snapshot()

            assert queue_state["pending_jobs"] == 0
            assert queue_state["stream_length"] == 2

            assert not await redis.exists(
                leases.key(session_id)
            )

            print("\n--- Worker Integration Summary ---")

            print(json.dumps({
                "session_status": completed["status"],
                "completed_steps": completed["completed_steps"],
                "fencing_token": completed["fencing_token"],
                "final_version": completed["version"],
                "original_docker_executions": pool_a.completed,
                "recovery_docker_executions": pool_b.completed,
                "recovery_provider_requests": (
                    gateway_b.get_metrics()["total_attempts"]
                ),
                "pending_jobs": queue_state["pending_jobs"],
                "duplicate_delivery_handled": True,
                "result": completed["result"]
            }, indent=4))

        finally:

            await redis.delete(
                queue.stream,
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

    print("\n[TEST] Persistent worker integration passed")


if __name__ == "__main__":

    asyncio.run(main())
