
import argparse
import asyncio
import json
import math
import time
import tracemalloc

from uuid import UUID, uuid4

from gateway.base import (
    AsyncBaseProvider,
    ModelResponse,
    ToolCall
)

from gateway.async_gateway import AsyncLLMGateway

from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue
from coordination.lease import RedisLeaseManager

from persistence.database import database_pool
from persistence.session_repository import SessionRepository

from runtime.service import HarnessRuntime
from sandbox.pool import AsyncSandboxPool

from example.sandbox_harness_demo import create_registry


class BenchmarkProvider(AsyncBaseProvider):

    def __init__(self, start_event):

        self.start_event = start_event

        self.active = 0
        self.peak_active = 0
        self.calls = 0

    async def complete(self, messages, tools):

        self.active += 1
        self.calls += 1

        self.peak_active = max(
            self.peak_active,
            self.active
        )

        try:

            await self.start_event.wait()

            # Simulate asynchronous provider latency

            await asyncio.sleep(0.05)

            last = messages[-1]

            if last["role"] == "tool":

                result = json.loads(last["content"])

                if result.get("status") != "success":

                    output = json.dumps({
                        "error": result
                    })

                else:

                    output = json.dumps({
                        "sum": int(result["stdout"].strip())
                    })

                return ModelResponse(
                    content=output,
                    finish_reason="stop",
                    tool_calls=[]
                )

            task = next(
                message["content"]
                for message in messages
                if message["role"] == "user"
            )

            number = int(task.split()[-1])

            return ModelResponse(
                content=None,
                finish_reason="tool_calls",
                tool_calls=[
                    ToolCall(
                        id=f"sum-{number}",
                        name="calculate_sum",
                        arguments=json.dumps({
                            "number": number
                        })
                    )
                ]
            )

        finally:

            self.active -= 1


def percentile(values, percent):

    ordered = sorted(values)

    index = math.ceil(
        len(ordered) * percent / 100
    ) - 1

    return ordered[max(0, index)]


async def main(session_count, sandbox_concurrency=2):

    start_event = asyncio.Event()

    async with (
        database_pool(
            min_size=2,
            max_size=12
        ) as db_pool,

        redis_client(
            max_connections=64
        ) as redis
    ):

        repository = SessionRepository(db_pool)

        existing = (
            await repository.list_recoverable_session_ids(
                limit=1
            )
        )

        if existing:

            raise RuntimeError(
                "Benchmark requires an exclusive database "
                "without unfinished managed sessions"
            )

        namespace = f"harness100:benchmark:{uuid4().hex}"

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
            max_concurrency=sandbox_concurrency,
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

        peak_running = 0

        async def get_counts():

            rows = await db_pool.fetch(
                """
                SELECT status, COUNT(*) AS total

                FROM sessions

                WHERE session_id = ANY($1::uuid[])

                GROUP BY status
                """,
                session_ids
            )

            return {
                row["status"]: row["total"]
                for row in rows
            }

        tracemalloc.start()

        try:

            await runtime.start()

            start = time.perf_counter()

            # 1. Submit distinct logical agent sessions

            for number in range(1, session_count + 1):

                submitted = await runtime.submit(
                    task=f"Calculate sum from 0 to {number}",
                    instructions="Use calculate_sum tool",
                    max_steps=3
                )

                session_id = UUID(
                    submitted["session_id"]
                )

                session_ids.append(session_id)

                expected[session_id] = (
                    number * (number + 1) // 2
                )

            submission_seconds = (
                time.perf_counter() - start
            )

            counts = await get_counts()

            outstanding = (
                counts.get("queued", 0)
                + counts.get("running", 0)
            )

            assert outstanding == session_count

            print(
                f"\n[PASS] {outstanding} logical sessions "
                "outstanding"
            )

            peak_running = counts.get("running", 0)

            # 2. Release simulated provider barrier

            start_event.set()

            # 3. Observe execution progress

            async def wait_for_completion():

                nonlocal peak_running

                previous_completed = -1

                while True:

                    counts = await get_counts()

                    completed = counts.get("completed", 0)

                    running = counts.get("running", 0)

                    peak_running = max(
                        peak_running,
                        running
                    )

                    if (
                        counts.get("failed", 0)
                        or counts.get("cancelled", 0)
                    ):

                        raise AssertionError(counts)

                    if completed != previous_completed:

                        print(
                            f"[LOAD] Completed: "
                            f"{completed}/{session_count} "
                            f"| Running: {running} "
                            f"| Queued: "
                            f"{counts.get('queued', 0)}"
                        )

                        previous_completed = completed

                    if completed == session_count:

                        state = await queue.snapshot()

                        if state["pending_jobs"] == 0:
                            return

                    await asyncio.sleep(0.25)

            await asyncio.wait_for(
                wait_for_completion(),
                timeout=900
            )

            elapsed = time.perf_counter() - start

            print("\n--- Ownership Diagnostics ---")

            ownership_anomalies = []

            for session_id in session_ids:
            
                stored = await repository.get_session(session_id)

                if (
                    stored["fencing_token"] != 1
                    or stored["version"] != 3
                ):

                    ownership_anomalies.append({
                        "session_id": str(session_id),
                        "task": stored["task"],
                        "status": stored["status"],
                        "fencing_token": stored["fencing_token"],
                        "version": stored["version"],
                        "completed_steps": stored["completed_steps"],
                        "result": stored["result"]
                    })

            print(json.dumps({
                "affected_sessions": len(ownership_anomalies),
                "anomalies": ownership_anomalies
            }, indent=4))

            print("\n--- Runtime Diagnostics ---")

            print(json.dumps(
                await runtime.snapshot(),
                indent=4
            ))


            # 4. Independently verify every stored result

            latencies = []

            for session_id in session_ids:

                session = await repository.get_session(
                    session_id
                )

                assert session["status"] == "completed"

                assert session["completed_steps"] == 2

                assert session["fencing_token"] == 1

                assert session["version"] == 3

                assert session["result"]["status"] == "finished"

                result = json.loads(
                    session["result"]["output"]
                )

                assert result == {
                    "sum": expected[session_id]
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
                ) == expected[session_id]

                latencies.append(
                    (
                        session["updated_at"]
                        - session["created_at"]
                    ).total_seconds()
                )

            print(
                f"[PASS] All {session_count} results verified"
            )

            # 5. Verify resource boundaries

            state = await runtime.snapshot()

            sandbox = state["sandbox"]

            gateway_metrics = state["gateways"]["benchmark"]

            assert peak_running <= 10

            assert provider.peak_active <= 5

            assert sandbox["peak_active_executions"] <= sandbox_concurrency

            assert (
                sandbox["completed_executions"]
                == session_count
            )

            assert (
                sandbox["result_counts"].get("success", 0)
                == session_count
            )

            assert (
                gateway_metrics["total_attempts"]
                == session_count * 2
            )

            assert (
                gateway_metrics["successful_attempts"]
                == session_count * 2
            )

            assert state["queue"]["pending_jobs"] == 0

            print("[PASS] Resource limits respected")

            # 6. Stop workers before checking cleanup

            await runtime.close()

            assert await redis.exists(
                *[leases.key(sid) for sid in session_ids]
            ) == 0

            _, peak_memory = (
                tracemalloc.get_traced_memory()
            )

            report = {
                "submitted_sessions": session_count,
                "verified_sessions": session_count,
                "initial_outstanding_sessions": outstanding,
                "configured_sandbox_concurrency": sandbox_concurrency,
                "submission_seconds": submission_seconds,
                "elapsed_seconds": elapsed,

                "throughput_sessions_per_second": (
                    session_count / elapsed
                ),

                "latency_seconds": {
                    "mean": sum(latencies) / len(latencies),
                    "p50": percentile(latencies, 50),
                    "p95": percentile(latencies, 95),
                    "p99": percentile(latencies, 99),
                    "maximum": max(latencies)
                },

                "configured_workers": 10,
                "peak_observed_running_sessions": peak_running,
                "peak_provider_concurrency": provider.peak_active,
                "peak_sandbox_slots": sandbox[
                    "peak_active_executions"
                ],

                "provider_requests": provider.calls,

                "docker_executions": sandbox[
                    "completed_executions"
                ],

                "peak_traced_python_memory_mib": (
                    peak_memory / (1024 ** 2)
                ),

                "pending_jobs": 0,
                "remaining_execution_leases": 0
            }

            print("\n--- Integrated Benchmark Report ---")

            print(json.dumps(report, indent=4))

        finally:

            start_event.set()

            try:

                await runtime.close()

            finally:

                tracemalloc.stop()

                await redis.delete(
                    queue.stream,
                    queue.index_key,
                    *[
                        leases.key(sid)
                        for sid in session_ids
                    ]
                )

                if session_ids:

                    await db_pool.execute(
                        """
                        DELETE FROM sessions

                        WHERE session_id = ANY($1::uuid[])
                        """,
                        session_ids
                    )

    print("[PASS] Benchmark resources cleaned up")

    print("\n[TEST] Integrated load benchmark passed")


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--sessions",
        type=int,
        choices=[10, 100],
        default=10
    )

    parser.add_argument(
        "--sandbox-concurrency",
        type=int,
        choices=[2, 4],
        default=2
    )

    args = parser.parse_args()

    asyncio.run(
        main(
            args.sessions,
            args.sandbox_concurrency
        )
    )
