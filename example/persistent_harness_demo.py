
import asyncio
import json
import time

from gateway.async_gateway import AsyncLLMGateway

from gateway.async_failover import (
    AsyncSessionFailoverProvider
)

from persistence.database import database_pool
from persistence.session_repository import SessionRepository

from runtime.persistent_harness import PersistentAsyncHarness

from sandbox.pool import AsyncSandboxPool

from example.sandbox_harness_demo import (
    SimulatedProvider,
    create_registry,
    verify
)


class CheckpointObservedProvider(SimulatedProvider):

    def __init__(self, repository, session_id):

        super().__init__()

        self.repository = repository
        self.session_id = session_id

        self.checkpoint_verified = False

    async def complete(self, messages, tools):

        tool_messages = [
            message
            for message in messages
            if message["role"] == "tool"
        ]

        if tool_messages:

            # Independently retrieve committed state

            checkpoint = await self.repository.get_session(
                self.session_id
            )

            assert checkpoint["status"] == "running"
            assert checkpoint["completed_steps"] == 1
            assert checkpoint["version"] == 2
            assert checkpoint["provider_name"] == "simulated"

            assert checkpoint["messages"] == messages

            tool_result = json.loads(
                checkpoint["messages"][-1]["content"]
            )

            assert tool_result["status"] == "success"
            assert tool_result["stdout"].strip() == "5050"

            self.checkpoint_verified = True

            print(
                "[PASS] Checkpoint persisted before next LLM call"
            )

        return await super().complete(
            messages,
            tools
        )


async def main():

    async with database_pool() as db_pool:

        repository = SessionRepository(db_pool)

        session = await repository.create_session(
            task="Calculate sum from 0 to 100",
            instructions="Use calculate_sum tool",
            max_steps=5
        )

        session_id = session["session_id"]

        try:

            sandbox_pool = AsyncSandboxPool(
                max_concurrency=2,
                max_queue_size=5
            )

            provider = CheckpointObservedProvider(
                repository,
                session_id
            )

            gateway = AsyncLLMGateway(
                provider=provider,
                max_concurrency=2
            )

            session_provider = AsyncSessionFailoverProvider({
                "simulated": gateway
            })

            registry = create_registry(sandbox_pool)

            harness = PersistentAsyncHarness(
                provider=session_provider,
                registry=registry,
                repository=repository
            )

            start = time.perf_counter()

            result = await harness.run_session(
                session_id=session_id,
                expected_version=0,
                verifier=verify
            )

            elapsed = time.perf_counter() - start

            # Independently retrieve final state

            stored = await repository.get_session(
                session_id
            )

            print("\n--- Agent Result ---")

            print(json.dumps(result, indent=4))

            print("\n--- Persisted Session ---")

            print(json.dumps(
                stored,
                indent=4,
                default=str
            ))

            print("\n--- Sandbox Metrics ---")

            print(json.dumps(
                sandbox_pool.snapshot(),
                indent=4
            ))

            # Verify complete pipeline

            assert result["status"] == "verified"

            assert json.loads(result["output"]) == {
                "sum": 5050
            }

            assert provider.checkpoint_verified

            assert stored["status"] == "completed"
            assert stored["completed_steps"] == 2
            assert stored["version"] == 3

            assert stored["provider_name"] == "simulated"

            assert stored["result"] == result

            assert len(stored["messages"]) == 5

            assert stored["messages"][-1]["role"] == "assistant"

            assert sandbox_pool.completed == 1

            assert sandbox_pool.active == 0

            assert sandbox_pool.admitted == 0

            assert gateway.get_metrics()["total_attempts"] == 2

            print("[PASS] Final result persisted")

            print("[PASS] Session history preserved")

            print(f"\nElapsed: {elapsed:.2f}s")

        finally:

            await db_pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )

    print("[PASS] Demonstration record cleaned up")

    print("\n[TEST] Persistent harness integration passed")


if __name__ == "__main__":

    asyncio.run(main())
