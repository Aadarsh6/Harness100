
import asyncio
import json
import time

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

        session_ids = []

        stop_event = asyncio.Event()

        worker_task = None

        try:

            # 1. Create persistent session

            session = await repository.create_session(
                task="Calculate sum from 0 to 100",
                instructions="Use calculate_sum tool",
                max_steps=5
            )

            session_id = session["session_id"]

            session_ids.append(session_id)

            pool_a = AsyncSandboxPool()
            pool_b = AsyncSandboxPool()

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

            # 2. Interrupt original execution

            await queue.publish(session_id)

            job = (await queue.receive("worker-a"))[0]

            try:

                await worker_a.process(job)

            except asyncio.CancelledError:

                print("[PASS] Original execution interrupted")

            else:

                raise AssertionError(
                    "Expected worker interruption"
                )

            checkpoint = await repository.get_session(
                session_id
            )

            assert checkpoint["status"] == "running"
            assert checkpoint["completed_steps"] == 1
            assert checkpoint["fencing_token"] == 1

            assert (
                await queue.snapshot()
            )["pending_jobs"] == 1

            print("[PASS] Unfinished job preserved")

            # 3. Start independent automatic consumer

            start = time.perf_counter()

            worker_task = asyncio.create_task(
                worker_b.run_forever(
                    stop_event,
                    reclaim_idle_ms=1000
                )
            )

            # Observe state without triggering recovery

            async def wait_for_completion(target_id):

                while True:

                    if worker_task.done():

                        await worker_task

                        raise RuntimeError(
                            "Worker stopped unexpectedly"
                        )

                    stored = await repository.get_session(
                        target_id
                    )

                    state = await queue.snapshot()

                    if (
                        stored["status"] == "completed"
                        and state["pending_jobs"] == 0
                    ):

                        return stored

                    if stored["status"] in {
                        "failed", "cancelled"
                    }:

                        raise AssertionError(stored)

                    await asyncio.sleep(0.1)

            completed = await asyncio.wait_for(
                wait_for_completion(session_id),
                timeout=30
            )

            recovery_elapsed = time.perf_counter() - start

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

            assert pool_a.completed == 1
            assert pool_b.completed == 0

            assert gateway_b.get_metrics()[
                "total_attempts"
            ] == 1

            print("[PASS] Automatic recovery completed")
            print("[PASS] No manual reclamation required")
            print("[PASS] Docker computation not repeated")

            # 4. Publish a completely new session

            fresh = await repository.create_session(
                task="Calculate sum from 0 to 100",
                instructions="Use calculate_sum tool",
                max_steps=5
            )

            fresh_id = fresh["session_id"]

            session_ids.append(fresh_id)

            await queue.publish(fresh_id)

            fresh_completed = await asyncio.wait_for(
                wait_for_completion(fresh_id),
                timeout=60
            )

            assert fresh_completed["fencing_token"] == 1

            assert fresh_completed["result"]["status"] == "verified"

            assert json.loads(
                fresh_completed["result"]["output"]
            ) == {"sum": 5050}

            assert pool_b.completed == 1

            assert gateway_b.get_metrics()[
                "total_attempts"
            ] == 3

            print("[PASS] New session automatically consumed")
            print("[PASS] Worker remains usable after recovery")

            # 5. Graceful worker shutdown

            stop_event.set()

            await asyncio.wait_for(
                worker_task,
                timeout=10
            )

            print("[PASS] Graceful worker shutdown")

            # 6. Verify final infrastructure state

            state = await queue.snapshot()

            assert state["pending_jobs"] == 0
            assert state["stream_length"] == 2

            for target_id in session_ids:

                assert not await redis.exists(
                    leases.key(target_id)
                )

            assert pool_b.active == 0
            assert pool_b.admitted == 0

            print("[PASS] No remaining execution leases")

            print("\n--- Automatic Worker Summary ---")

            print(json.dumps({
                "automatically_recovered_sessions": 1,
                "automatically_consumed_new_sessions": 1,
                "recovery_observation_seconds": recovery_elapsed,
                "recovery_docker_executions": 0,
                "new_session_docker_executions": pool_b.completed,
                "pending_jobs": state["pending_jobs"],
                "worker_stopped": worker_task.done()
            }, indent=4))

        finally:

            stop_event.set()

            if worker_task is not None:

                if not worker_task.done():
                    worker_task.cancel()

                await asyncio.gather(
                    worker_task,
                    return_exceptions=True
                )

            await redis.delete(queue.stream)

            for target_id in session_ids:

                await redis.delete(
                    leases.key(target_id)
                )

                await db_pool.execute(
                    """
                    DELETE FROM sessions
                    WHERE session_id = $1
                    """,
                    target_id
                )

    print("[PASS] Demonstration resources cleaned up")

    print("\n[TEST] Automatic worker recovery passed")


if __name__ == "__main__":

    asyncio.run(main())
