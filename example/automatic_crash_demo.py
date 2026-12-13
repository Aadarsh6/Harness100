
import asyncio
import json
import sys
import time

from uuid import UUID, uuid4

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

from example.process_crash_demo import (
    CrashTestProvider,
    CHECKPOINT_MARKER
)


LEASE_TTL_MS = 8000


async def worker(mode, namespace, session_id):

    async with (
        database_pool() as db_pool,
        redis_client() as redis
    ):

        repository = SessionRepository(db_pool)

        queue = RedisJobQueue(
            redis,
            stream=f"{namespace}:jobs"
        )

        leases = RedisLeaseManager(
            redis,
            prefix=f"{namespace}:lease"
        )

        sandbox_pool = AsyncSandboxPool()

        provider = (
            CrashTestProvider()
            if mode == "original"
            else SimulatedProvider()
        )

        gateway = AsyncLLMGateway(
            provider=provider
        )

        agent_worker = PersistentWorker(
            worker_id=f"worker-{mode}",
            queue=queue,
            lease_manager=leases,
            repository=repository,
            gateways={"simulated": gateway},
            registry_factory=lambda: create_registry(
                sandbox_pool
            ),
            verifier=verify,
            lease_ttl_ms=LEASE_TTL_MS,
            heartbeat_interval=1.0
        )

        stop_event = asyncio.Event()

        await queue.initialize()

        print("[WORKER_READY]", flush=True)

        # Original worker runs until forcibly terminated

        if mode == "original":

            await agent_worker.run_forever(
                stop_event,
                reclaim_idle_ms=1000
            )

            return

        # Recovery worker runs its normal consumer loop

        worker_task = asyncio.create_task(
            agent_worker.run_forever(
                stop_event,
                reclaim_idle_ms=1000
            )
        )

        try:

            # Observe completion for test shutdown only.
            # This does not trigger recovery.

            while True:

                if worker_task.done():

                    await worker_task

                    raise RuntimeError(
                        "Worker stopped unexpectedly"
                    )

                stored = await repository.get_session(
                    session_id
                )

                state = await queue.snapshot()

                if stored["status"] in {
                    "failed", "cancelled"
                }:

                    raise AssertionError(stored)

                if (
                    stored["status"] == "completed"
                    and state["pending_jobs"] == 0
                ):

                    break

                await asyncio.sleep(0.1)

            stop_event.set()

            await asyncio.wait_for(
                worker_task,
                timeout=10
            )

            # Verify recovery performed no repeated tools

            assert sandbox_pool.completed == 0

            assert gateway.get_metrics()[
                "total_attempts"
            ] == 1

            print("[PASS] Zero repeated Docker executions")
            print("[PASS] One recovery provider request")
            print("[PASS] Recovery worker stopped gracefully")

        finally:

            stop_event.set()

            if not worker_task.done():
                worker_task.cancel()

            await asyncio.gather(
                worker_task,
                return_exceptions=True
            )


async def launch_worker(mode, namespace, session_id):

    return await asyncio.create_subprocess_exec(
        sys.executable,
        "-u",
        "-m",
        "example.automatic_crash_demo",
        mode,
        namespace,
        str(session_id),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT
    )


async def wait_for_marker(process, marker):

    while True:

        line = await process.stdout.readline()

        if not line:

            raise RuntimeError(
                f"Worker exited before {marker}"
            )

        text = line.decode(
            "utf-8",
            errors="replace"
        ).strip()

        print(text)

        if text == marker:
            return


async def stop_process(process):

    if process is None:
        return

    if process.returncode is None:

        try:
            process.kill()

        except ProcessLookupError:
            pass

        await process.communicate()


async def main():

    original = None
    recovery = None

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

        lease_key = leases.key(session_id)

        try:

            # 1. Start original worker

            original = await launch_worker(
                "original",
                namespace,
                session_id
            )

            print("Original worker PID:", original.pid)

            await asyncio.wait_for(
                wait_for_marker(
                    original,
                    "[WORKER_READY]"
                ),
                timeout=30
            )

            await queue.publish(session_id)

            # 2. Wait for committed checkpoint

            await asyncio.wait_for(
                wait_for_marker(
                    original,
                    CHECKPOINT_MARKER
                ),
                timeout=60
            )

            checkpoint = await repository.get_session(
                session_id
            )

            assert checkpoint["status"] == "running"
            assert checkpoint["completed_steps"] == 1
            assert checkpoint["version"] == 2
            assert checkpoint["fencing_token"] == 1

            assert (
                await queue.snapshot()
            )["pending_jobs"] == 1

            print("[PASS] Durable checkpoint confirmed")

            # 3. Start recovery worker BEFORE the crash

            recovery = await launch_worker(
                "recovery",
                namespace,
                session_id
            )

            print("Recovery worker PID:", recovery.pid)

            await asyncio.wait_for(
                wait_for_marker(
                    recovery,
                    "[WORKER_READY]"
                ),
                timeout=30
            )

            assert original.returncode is None
            assert recovery.returncode is None

            assert await repository.get_session(
                session_id
            ) == checkpoint

            old_lease = await redis.get(lease_key)

            assert old_lease is not None

            ttl_before_crash = await redis.pttl(
                lease_key
            )

            assert ttl_before_crash > 0

            print("[PASS] Both worker processes running")

            print(
                f"Lease TTL before crash: "
                f"{ttl_before_crash}ms"
            )

            # 4. Abruptly kill original worker

            print("\n[FAULT] Killing original worker")

            crash_start = time.perf_counter()

            original.kill()

            await asyncio.wait_for(
                original.communicate(),
                timeout=10
            )

            assert original.returncode != 0

            print("[PASS] Original process terminated")

            # Its finally block did not release the lease

            assert await redis.get(lease_key) == old_lease

            print("[PASS] Crashed worker lease still exists")

            # 5. Wait for automatic recovery.
            # No manual release, reclaim or resume calls.

            stdout, _ = await asyncio.wait_for(
                recovery.communicate(),
                timeout=45
            )

            elapsed = time.perf_counter() - crash_start

            print(stdout.decode(
                "utf-8",
                errors="replace"
            ))

            assert recovery.returncode == 0

            # 6. Independently verify final state

            completed = await repository.get_session(
                session_id
            )

            assert completed["status"] == "completed"
            assert completed["completed_steps"] == 2
            assert completed["version"] == 4
            assert completed["fencing_token"] == 2

            assert completed["result"]["status"] == "verified"

            assert json.loads(
                completed["result"]["output"]
            ) == {"sum": 5050}

            assert (
                completed["messages"][:-1]
                == checkpoint["messages"]
            )

            assert (
                await queue.snapshot()
            )["pending_jobs"] == 0

            assert not await redis.exists(lease_key)

            print("[PASS] Automatic cross-process recovery")
            print("[PASS] Committed history preserved")
            print("[PASS] Final result verified")
            print("[PASS] No pending jobs or remaining leases")

            print("\n--- Automatic Crash Recovery Summary ---")

            print(json.dumps({
                "original_worker_pid": original.pid,
                "original_exit_code": original.returncode,
                "recovery_worker_pid": recovery.pid,
                "recovery_exit_code": recovery.returncode,
                "lease_ttl_before_crash_ms": ttl_before_crash,
                "crash_to_recovery_worker_exit_seconds": elapsed,
                "original_fencing_token": 1,
                "final_fencing_token": 2,
                "final_version": completed["version"],
                "completed_steps": completed["completed_steps"],
                "pending_jobs": 0,
                "result": completed["result"]
            }, indent=4))

        finally:

            await stop_process(original)
            await stop_process(recovery)

            await redis.delete(
                queue.stream,
                lease_key
            )

            await db_pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )

    print("[PASS] Demonstration resources cleaned up")

    print("\n[TEST] Automatic process-crash recovery passed")


if __name__ == "__main__":

    if len(sys.argv) == 1:

        asyncio.run(main())

    else:

        asyncio.run(worker(
            sys.argv[1],
            sys.argv[2],
            UUID(sys.argv[3])
        ))
