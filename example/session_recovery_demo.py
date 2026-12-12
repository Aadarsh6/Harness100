
import asyncio
import json
import time

from gateway.async_gateway import AsyncLLMGateway

from gateway.async_failover import (
    AsyncSessionFailoverProvider
)

from gateway.pinned_provider import PinnedSessionProvider

from persistence.database import database_pool

from persistence.session_repository import (
    SessionRepository,
    SessionConflictError
)

from runtime.persistent_harness import PersistentAsyncHarness

from sandbox.pool import AsyncSandboxPool

from example.sandbox_harness_demo import (
    SimulatedProvider,
    create_registry,
    verify
)


# Interrupt execution after the first checkpoint

class InterruptedProvider(SimulatedProvider):

    async def complete(self, messages, tools):

        if any(
            message["role"] == "tool"
            for message in messages
        ):

            print(
                "[FAULT] Simulating interrupted execution"
            )

            raise asyncio.CancelledError(
                "Simulated worker interruption"
            )

        return await super().complete(
            messages,
            tools
        )


async def original_execution():

    async with database_pool() as db_pool:

        repository = SessionRepository(db_pool)

        session = await repository.create_session(
            task="Calculate sum from 0 to 100",
            instructions="Use calculate_sum tool",
            max_steps=5
        )

        session_id = session["session_id"]

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        gateway = AsyncLLMGateway(
            provider=InterruptedProvider(),
            max_concurrency=2
        )

        session_provider = AsyncSessionFailoverProvider({
            "simulated": gateway
        })

        harness = PersistentAsyncHarness(
            provider=session_provider,
            registry=create_registry(sandbox_pool),
            repository=repository
        )

        try:

            await harness.run_session(
                session_id,
                verifier=verify
            )

        except asyncio.CancelledError:

            print("[PASS] Original execution interrupted")

        else:

            raise AssertionError(
                "Expected execution interruption"
            )

        # Confirm the last committed checkpoint

        checkpoint = await repository.get_session(
            session_id
        )

        assert checkpoint["status"] == "running"
        assert checkpoint["completed_steps"] == 1
        assert checkpoint["version"] == 2
        assert checkpoint["provider_name"] == "simulated"
        assert checkpoint["result"] is None

        assert len(checkpoint["messages"]) == 4

        assert sandbox_pool.completed == 1
        assert sandbox_pool.active == 0
        assert sandbox_pool.admitted == 0

        print("[PASS] Checkpoint survived interruption")

        print("\n--- Interrupted Session ---")

        print(json.dumps(
            checkpoint,
            indent=4,
            default=str
        ))

        return checkpoint


async def recovered_execution(checkpoint):

    # Entirely new database pool and runtime objects

    async with database_pool() as db_pool:

        repository = SessionRepository(db_pool)

        session_id = checkpoint["session_id"]

        restored = await repository.get_session(
            session_id
        )

        assert restored == checkpoint

        print("[PASS] State restored using new database pool")

        # New sandbox pool

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        # New provider and gateway

        provider = SimulatedProvider()

        gateway = AsyncLLMGateway(
            provider=provider,
            max_concurrency=2
        )

        session_provider = PinnedSessionProvider(
            provider_name="simulated",
            gateway=gateway
        )

        # New harness

        harness = PersistentAsyncHarness(
            provider=session_provider,
            registry=create_registry(sandbox_pool),
            repository=repository
        )

        result = await harness.resume_session(
            session_id=session_id,
            expected_version=restored["version"],
            verifier=verify
        )

        completed = await repository.get_session(
            session_id
        )

        # Verify recovered execution

        assert result["status"] == "verified"

        assert json.loads(result["output"]) == {
            "sum": 5050
        }

        assert result["steps"] == 2

        assert completed["status"] == "completed"
        assert completed["completed_steps"] == 2
        assert completed["version"] == 4
        assert completed["result"] == result

        assert completed["provider_name"] == "simulated"

        assert (
            completed["messages"][:-1]
            == checkpoint["messages"]
        )

        # Most important recovery assertions

        assert sandbox_pool.completed == 0

        assert gateway.get_metrics()["total_attempts"] == 1

        assert provider.tool_result == json.loads(
            checkpoint["messages"][-1]["content"]
        )

        print("[PASS] Original provider affinity restored")

        print("[PASS] Committed history preserved")

        print("[PASS] Recovery started from unfinished step")

        print("[PASS] Docker computation was not repeated")

        print("[PASS] Final result committed")

        # Completed sessions cannot be reclaimed

        try:

            await repository.reclaim_interrupted_session(
                session_id,
                completed["version"]
            )

        except SessionConflictError:

            print("[PASS] Completed session protected")

        else:

            raise AssertionError(
                "Completed session was reclaimed"
            )

        print("\n--- Recovered Session ---")

        print(json.dumps(
            completed,
            indent=4,
            default=str
        ))

        print("\n--- Recovery Sandbox Metrics ---")

        print(json.dumps(
            sandbox_pool.snapshot(),
            indent=4
        ))

        print("\n--- Recovery Gateway Metrics ---")

        print(json.dumps(
            gateway.get_metrics(),
            indent=4
        ))


async def main():

    start = time.perf_counter()

    checkpoint = await original_execution()

    print("\n[RECOVERY] Creating fresh runtime")

    try:

        await recovered_execution(checkpoint)

    finally:

        async with database_pool() as pool:

            await pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                checkpoint["session_id"]
            )

    print("[PASS] Demonstration record cleaned up")

    elapsed = time.perf_counter() - start

    print(f"\nTotal elapsed: {elapsed:.2f}s")

    print("\n[TEST] Durable session recovery passed")


if __name__ == "__main__":

    asyncio.run(main())
