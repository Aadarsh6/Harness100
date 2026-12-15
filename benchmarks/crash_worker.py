import asyncio
import json
import sys

from pathlib import Path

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


class CrashProvider(BenchmarkProvider):

    def __init__(self, start_event):

        super().__init__(start_event)

        self.checkpoint_reached = asyncio.Event()

    async def complete(self, messages, tools):

        if messages[-1]["role"] == "tool":

            print("[CHAOS] Committed tool result received")

            self.checkpoint_reached.set()

            # Block until the OS process is killed
            await asyncio.Event().wait()

        return await super().complete(messages, tools)


def write_state(path, data):

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(data),
        encoding="utf-8"
    )

    temporary.replace(path)


async def main(namespace, state_file):

    start_event = asyncio.Event()
    start_event.set()

    state_path = Path(state_file)

    async with (
        database_pool() as db,
        redis_client() as redis
    ):

        repository = SessionRepository(db)

        queue = RedisJobQueue(
            redis,
            stream=f"{namespace}:jobs"
        )

        leases = RedisLeaseManager(
            redis,
            prefix=f"{namespace}:lease"
        )

        provider = CrashProvider(start_event)

        gateway = AsyncLLMGateway(
            provider=provider,
            max_concurrency=1,
            max_attempts=1
        )

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=1,
            max_queue_size=2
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
            worker_count=1
        )

        try:

            await runtime.start()

            submitted = await runtime.submit(
                task="Calculate sum from 0 to 100",
                instructions="Use calculate_sum tool",
                max_steps=3
            )

            session_id = submitted["session_id"]

            write_state(state_path, {
                "session_id": session_id,
                "ready": False
            })

            await provider.checkpoint_reached.wait()

            snapshot = await runtime.snapshot()

            write_state(state_path, {
                "session_id": session_id,
                "ready": True,
                "metrics": snapshot
            })

            print("[CHAOS] Worker ready for process termination")

            await asyncio.Event().wait()

        finally:

            await runtime.close()


if __name__ == "__main__":

    asyncio.run(main(sys.argv[1], sys.argv[2]))