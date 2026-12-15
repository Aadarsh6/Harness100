import argparse
import asyncio
import json
import sys
import tempfile
import time

from pathlib import Path
from uuid import UUID, uuid4

from benchmarks.integrated_load import BenchmarkProvider

from gateway.async_gateway import AsyncLLMGateway

from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue
from coordination.lease import RedisLeaseManager

from persistence.database import database_pool
from persistence.session_repository import SessionRepository

from runtime.service import HarnessRuntime
from sandbox.pool import AsyncSandboxPool

from example.sandbox_harness_demo import create_registry


async def wait_for_ready(process, state_path):

    while True:

        if process.returncode is not None:
            raise RuntimeError(
                f"Crash worker exited: {process.returncode}"
            )

        if state_path.exists():

            state = json.loads(
                state_path.read_text(encoding="utf-8")
            )

            if state.get("ready"):
                return state

        await asyncio.sleep(0.1)


async def main(session_count):

    namespace = f"harness100:chaos:{uuid4().hex}"

    start_event = asyncio.Event()

    async with (
        database_pool(
            min_size=2,
            max_size=12
        ) as db,

        redis_client(
            max_connections=64
        ) as redis
    ):

        repository = SessionRepository(db)

        existing = await repository.list_recoverable_session_ids(
            limit=1
        )

        if existing:
            raise RuntimeError(
                "Use an exclusive development database "
                "without unfinished managed sessions"
            )

        queue = RedisJobQueue(
            redis,
            stream=f"{namespace}:jobs"
        )

        leases = RedisLeaseManager(
            redis,
            prefix=f"{namespace}:lease"
        )

        provider = BenchmarkProvider(start_event)

        gateway = AsyncLLMGateway(
            provider=provider,
            max_concurrency=5,
            max_attempts=1
        )

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=4,
            max_queue_size=10
        )

        runtime = HarnessRuntime(
            repository=repository,
            queue=queue,
            lease_manager=leases,
            gateways={"benchmark": gateway},
            sandbox_pool=sandbox_pool,
            registry_factory=lambda: create_registry(
                sandbox_pool
            ),
            worker_count=10,
            reconcile_interval=2.0
        )

        session_ids = []
        expected = {}

        process = None
        runtime_started = False

        with tempfile.TemporaryDirectory() as directory:

            state_path = Path(directory) / "worker.json"

            try:

                # 1. Start independent worker process

                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-u",
                    "-m",
                    "benchmarks.crash_worker",
                    namespace,
                    str(state_path)
                )

                print(
                    f"[CHAOS] Crash worker PID: {process.pid}"
                )

                state = await asyncio.wait_for(
                    wait_for_ready(process, state_path),
                    timeout=120
                )

                victim_id = UUID(state["session_id"])

                session_ids.append(victim_id)
                expected[victim_id] = 5050

                before = await repository.get_session(
                    victim_id
                )

                assert before["status"] == "running"
                assert before["completed_steps"] == 1
                assert before["fencing_token"] == 1
                assert before["version"] == 2

                committed_messages = before["messages"]

                original_tool = next(
                    message
                    for message in committed_messages
                    if message["role"] == "tool"
                )

                original_result = json.loads(
                    original_tool["content"]
                )

                original_container = original_result[
                    "container_name"
                ]

                assert original_result["status"] == "success"

                assert int(
                    original_result["stdout"].strip()
                ) == 5050

                assert (
                    state["metrics"]["sandbox"]
                    ["completed_executions"] == 1
                )

                print("[PASS] Victim checkpoint verified")

                # 2. Start surviving workers

                await runtime.start()
                runtime_started = True

                for number in range(1, session_count):

                    submitted = await runtime.submit(
                        task=f"Calculate sum from 0 to {number}",
                        instructions="Use calculate_sum tool",
                        max_steps=3
                    )

                    sid = UUID(submitted["session_id"])

                    session_ids.append(sid)

                    expected[sid] = (
                        number * (number + 1) // 2
                    )

                # Ensure surviving workers are active

                async def wait_for_activity():

                    while provider.active == 0:
                        await asyncio.sleep(0.05)

                await asyncio.wait_for(
                    wait_for_activity(),
                    timeout=30
                )

                current = await repository.get_session(
                    victim_id
                )

                assert current["status"] == "running"
                assert current["fencing_token"] == 1
                assert current["version"] == 2

                ttl = await redis.pttl(
                    leases.key(victim_id)
                )

                assert ttl > 0

                print(
                    f"[CHAOS] Victim lease TTL: {ttl} ms"
                )

                # 3. Abruptly terminate the victim process

                assert process.returncode is None

                crash_time = time.perf_counter()

                process.kill()

                await asyncio.wait_for(
                    process.wait(),
                    timeout=15
                )

                print(
                    f"[CHAOS] Worker terminated. "
                    f"Exit code: {process.returncode}"
                )

                remaining_ttl = await redis.pttl(
                    leases.key(victim_id)
                )

                print(
                    f"[CHAOS] Lease TTL after crash: "
                    f"{remaining_ttl} ms"
                )

                # Allow surviving sessions to proceed

                start_event.set()

                # 4. Monitor completion and recovery

                recovery_seconds = None

                async def wait_for_completion():

                    nonlocal recovery_seconds

                    previous_completed = -1

                    while True:

                        rows = await db.fetch(
                            """
                            SELECT session_id, status

                            FROM sessions

                            WHERE session_id = ANY($1::uuid[])
                            """,
                            session_ids
                        )

                        completed = sum(
                            row["status"] == "completed"
                            for row in rows
                        )

                        if any(
                            row["status"] in (
                                "failed", "cancelled"
                            )
                            for row in rows
                        ):
                            raise AssertionError(
                                "Unexpected terminal failure"
                            )

                        victim = next(
                            row for row in rows
                            if row["session_id"] == victim_id
                        )

                        if (
                            victim["status"] == "completed"
                            and recovery_seconds is None
                        ):

                            recovery_seconds = (
                                time.perf_counter()
                                - crash_time
                            )

                            print(
                                "[PASS] Victim recovered in "
                                f"{recovery_seconds:.3f}s"
                            )

                        if completed != previous_completed:

                            print(
                                f"[CHAOS] Completed: "
                                f"{completed}/{session_count}"
                            )

                            previous_completed = completed

                        if completed == session_count:

                            snapshot = await queue.snapshot()

                            if snapshot["pending_jobs"] == 0:
                                return

                        await asyncio.sleep(0.25)

                await asyncio.wait_for(
                    wait_for_completion(),
                    timeout=900
                )

                elapsed = (
                    time.perf_counter() - crash_time
                )

                # 5. Verify every result independently

                for sid in session_ids:

                    session = await repository.get_session(
                        sid
                    )

                    assert session["status"] == "completed"
                    assert session["completed_steps"] == 2
                    assert session["result"]["status"] == "finished"

                    result = json.loads(
                        session["result"]["output"]
                    )

                    assert result == {
                        "sum": expected[sid]
                    }

                    tool_messages = [
                        message
                        for message in session["messages"]
                        if message["role"] == "tool"
                    ]

                    assert len(tool_messages) == 1

                    tool_result = json.loads(
                        tool_messages[0]["content"]
                    )

                    assert tool_result["status"] == "success"

                    assert int(
                        tool_result["stdout"].strip()
                    ) == expected[sid]

                    if sid == victim_id:

                        assert session["fencing_token"] == 2
                        assert session["version"] == 4

                        assert (
                            session["messages"][
                                :len(committed_messages)
                            ] == committed_messages
                        )

                        assert (
                            tool_result["container_name"]
                            == original_container
                        )

                    else:

                        assert session["fencing_token"] == 1
                        assert session["version"] == 3

                print("[PASS] All session results verified")

                print(
                    "[PASS] Victim's committed history preserved"
                )

                # 6. Verify surviving runtime metrics

                snapshot = await runtime.snapshot()

                sandbox = snapshot["sandbox"]

                assert sandbox["completed_executions"] == (
                    session_count - 1
                )

                assert sandbox["result_counts"].get(
                    "success", 0
                ) == session_count - 1

                assert provider.calls == (
                    (session_count - 1) * 2 + 1
                )

                assert provider.peak_active <= 5

                assert sandbox["peak_active_executions"] <= 4

                assert snapshot["queue"]["pending_jobs"] == 0

                await runtime.close()
                runtime_started = False

                remaining_leases = await redis.exists(
                    *[
                        leases.key(sid)
                        for sid in session_ids
                    ]
                )

                assert remaining_leases == 0

                print("\n--- Chaos Benchmark Report ---")

                print(json.dumps({
                    "submitted_sessions": session_count,
                    "verified_sessions": session_count,
                    "terminated_worker_processes": 1,
                    "victim_session_id": str(victim_id),
                    "victim_fencing_token_before": 1,
                    "victim_fencing_token_after": 2,
                    "victim_version_before": 2,
                    "victim_version_after": 4,
                    "victim_recovery_seconds": recovery_seconds,
                    "post_crash_workload_seconds": elapsed,
                    "victim_original_docker_executions": 1,
                    "survivor_docker_executions": sandbox[
                        "completed_executions"
                    ],
                    "survivor_provider_calls": provider.calls,
                    "repeated_committed_tool_executions": 0,
                    "peak_survivor_provider_concurrency":
                        provider.peak_active,
                    "peak_survivor_sandbox_slots": sandbox[
                        "peak_active_executions"
                    ],
                    "pending_jobs": 0,
                    "remaining_execution_leases": remaining_leases
                }, indent=4))

            finally:

                # 7. Clean up isolated benchmark resources

                start_event.set()

                if (
                    process is not None
                    and process.returncode is None
                ):

                    process.kill()
                    await process.wait()

                if runtime_started:
                    await runtime.close()

                if state_path.exists():

                    state = json.loads(
                        state_path.read_text(
                            encoding="utf-8"
                        )
                    )

                    sid = UUID(state["session_id"])

                    if sid not in session_ids:
                        session_ids.append(sid)

                await redis.delete(
                    queue.stream,
                    queue.index_key,
                    *[
                        leases.key(sid)
                        for sid in session_ids
                    ]
                )

                if session_ids:

                    await db.execute(
                        """
                        DELETE FROM sessions

                        WHERE session_id = ANY($1::uuid[])
                        """,
                        session_ids
                    )

    print("[PASS] Benchmark resources cleaned up")
    print("[TEST] Chaos load benchmark passed")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--sessions",
        type=int,
        choices=[10, 100],
        default=10
    )

    args = parser.parse_args()

    asyncio.run(main(args.sessions))
    