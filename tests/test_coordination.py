
import asyncio
import os

from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue
from coordination.lease import RedisLeaseManager
from coordination.reconciler import QueueReconciler

from coordination.heartbeat import (
    run_with_lease,
    LeaseLostError
)

from persistence.database import database_pool
from persistence.session_repository import SessionRepository

from gateway.base import AsyncBaseProvider, ModelResponse
from gateway.async_gateway import AsyncLLMGateway

from runtime.worker import PersistentWorker
from runtime.tools import ToolRegistry
from runtime.service import HarnessRuntime
from sandbox.pool import AsyncSandboxPool
from persistence.session_repository import SessionConflictError

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_COORD_TESTS") != "1",
        reason="Coordination integration tests disabled"
    )
]


@asynccontextmanager
async def redis_case():

    async with redis_client() as client:

        namespace = f"harness100:test:{uuid4().hex}"

        queue = RedisJobQueue(
            client,
            stream=f"{namespace}:jobs"
        )

        leases = RedisLeaseManager(
            client,
            prefix=f"{namespace}:lease"
        )

        session_ids = []

        try:

            await queue.initialize()

            yield client, queue, leases, session_ids

        finally:

            await client.delete(
                queue.stream,
                queue.index_key,
                *[
                    leases.key(session_id)
                    for session_id in session_ids
                ]
            )


@asynccontextmanager
async def database_case():

    async with redis_case() as context:

        client, queue, leases, session_ids = context

        async with database_pool() as pool:

            repository = SessionRepository(pool)

            async def create():

                session = await repository.create_session(
                    task="Coordination integration test",
                    instructions="Return the final answer"
                )

                session_ids.append(session["session_id"])

                return session

            try:

                yield repository, queue, leases, create

            finally:

                for session_id in session_ids:

                    await pool.execute(
                        """
                        DELETE FROM sessions
                        WHERE session_id = $1
                        """,
                        session_id
                    )


# 1. Reliable queue redelivery

async def test_queue_redelivery():

    async with redis_case() as context:

        client, queue, leases, ids = context

        session_id = uuid4()

        message_id = await queue.publish(session_id)

        jobs = await queue.receive(
            "worker-a",
            block_ms=0
        )

        assert len(jobs) == 1

        assert jobs[0].message_id == message_id

        assert (
            await queue.snapshot()
        )["pending_jobs"] == 1

        async def reclaim():

            cursor = "0-0"

            while True:

                batch = await queue.reclaim(
                    consumer="worker-b",
                    min_idle_ms=10,
                    cursor=cursor
                )

                if batch.jobs:
                    return batch.jobs

                cursor = batch.next_cursor

                await asyncio.sleep(0.02)

        recovered = await asyncio.wait_for(
            reclaim(),
            timeout=5
        )

        assert recovered == jobs

        assert await queue.acknowledge(message_id)

        assert not await queue.acknowledge(message_id)

        assert (
            await queue.snapshot()
        )["pending_jobs"] == 0


# 2. Idempotent publication and repair

async def test_publish_once():

    async with redis_case() as context:

        client, queue, leases, ids = context

        session_id = uuid4()

        results = await asyncio.gather(
            *[
                queue.publish_once(session_id)
                for _ in range(5)
            ]
        )

        assert sum(
            created for _, created in results
        ) == 1

        assert len({
            message_id
            for message_id, _ in results
        }) == 1

        assert await client.xlen(queue.stream) == 1

        original_id = results[0][0]

        await client.xdel(
            queue.stream,
            original_id
        )

        replacement_id, created = (
            await queue.publish_once(session_id)
        )

        assert created

        assert replacement_id != original_id

        assert await client.xlen(queue.stream) == 1


# 3. Lease ownership protection

async def test_lease_ownership():

    async with redis_case() as context:

        client, queue, leases, ids = context

        session_id = uuid4()

        ids.append(session_id)

        results = await asyncio.gather(
            leases.acquire(session_id, "worker-a"),
            leases.acquire(session_id, "worker-b")
        )

        owners = [
            lease for lease in results
            if lease is not None
        ]

        assert len(owners) == 1

        original = owners[0]

        assert await leases.renew(original)

        assert await leases.release(original)

        replacement = await leases.acquire(
            session_id,
            "worker-c"
        )

        assert replacement is not None

        assert replacement.token != original.token

        assert not await leases.renew(original)

        assert not await leases.release(original)

        assert await leases.is_owner(replacement)

        assert await leases.release(replacement)


# 4. Heartbeat failure cancels execution

async def test_heartbeat_ownership_loss():

    async with redis_case() as context:

        client, queue, leases, ids = context

        session_id = uuid4()

        ids.append(session_id)

        lease = await leases.acquire(
            session_id,
            "worker-a"
        )

        assert lease is not None

        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def operation():

            started.set()

            try:

                await asyncio.Event().wait()

            finally:

                cancelled.set()

        task = asyncio.create_task(
            run_with_lease(
                leases,
                lease,
                operation,
                interval_seconds=0.1
            )
        )

        try:

            await asyncio.wait_for(
                started.wait(),
                timeout=5
            )

            assert await leases.release(lease)

            replacement = await leases.acquire(
                session_id,
                "worker-b"
            )

            assert replacement is not None

            with pytest.raises(LeaseLostError):

                await asyncio.wait_for(
                    task,
                    timeout=5
                )

            assert cancelled.is_set()

            assert await leases.is_owner(replacement)

        finally:

            if not task.done():
                task.cancel()

            await asyncio.gather(
                task,
                return_exceptions=True
            )


# 5. External cancellation cleans up execution

async def test_supervisor_cancellation():

    async with redis_case() as context:

        client, queue, leases, ids = context

        session_id = uuid4()

        ids.append(session_id)

        lease = await leases.acquire(
            session_id,
            "worker-a"
        )

        assert lease is not None

        started = asyncio.Event()
        stopped = asyncio.Event()

        async def operation():

            started.set()

            try:

                await asyncio.Event().wait()

            finally:

                stopped.set()

        task = asyncio.create_task(
            run_with_lease(
                leases,
                lease,
                operation,
                interval_seconds=0.1
            )
        )

        try:

            await asyncio.wait_for(
                started.wait(),
                timeout=5
            )

            task.cancel()

            with pytest.raises(asyncio.CancelledError):

                await task

            assert stopped.is_set()

            # Lease release remains caller responsibility

            assert await leases.is_owner(lease)

            assert await leases.release(lease)

        finally:

            if not task.done():
                task.cancel()

            await asyncio.gather(
                task,
                return_exceptions=True
            )


# 6. Reconciliation eligibility

async def test_reconciliation():

    async with database_case() as context:

        repository, queue, leases, create = context

        queued = await create()
        terminal = await create()
        legacy = await create()

        await repository.cancel_session(
            terminal["session_id"],
            expected_version=0
        )

        await repository.start_session(
            legacy["session_id"],
            expected_version=0
        )

        reconciler = QueueReconciler(
            repository,
            queue
        )

        message_id, created = (
            await reconciler.reconcile_session(
                queued["session_id"]
            )
        )

        assert created

        assert await reconciler.reconcile_session(
            queued["session_id"]
        ) == (message_id, False)

        assert await reconciler.reconcile_session(
            terminal["session_id"]
        ) is None

        assert await reconciler.reconcile_session(
            legacy["session_id"]
        ) is None

        assert (
            await queue.snapshot()
        )["stream_length"] == 1


# 7. Automatic periodic repair

async def test_periodic_reconciliation(monkeypatch):

    async with database_case() as context:

        repository, queue, leases, create = context

        session = await create()

        session_id = session["session_id"]

        # Restrict scanning to our isolated test session.
        # Actual retrieval and publication remain real.

        async def test_session_ids(
            after=None,
            limit=100
        ):

            return [session_id] if after is None else []

        monkeypatch.setattr(
            repository,
            "list_recoverable_session_ids",
            test_session_ids
        )

        reconciler = QueueReconciler(
            repository,
            queue
        )

        stop_event = asyncio.Event()

        task = asyncio.create_task(
            reconciler.run_forever(
                stop_event,
                interval_seconds=0.1
            )
        )

        try:

            async def wait_for_job():

                while True:

                    if task.done():

                        await task

                        raise RuntimeError(
                            "Reconciler stopped unexpectedly"
                        )

                    state = await queue.snapshot()

                    if state["stream_length"] == 1:
                        return

                    await asyncio.sleep(0.05)

            await asyncio.wait_for(
                wait_for_job(),
                timeout=5
            )

            # Allow additional reconciliation cycles

            await asyncio.sleep(0.3)

            assert (
                await queue.snapshot()
            )["stream_length"] == 1

            stop_event.set()

            await asyncio.wait_for(
                task,
                timeout=5
            )

        finally:

            stop_event.set()

            if not task.done():
                task.cancel()

            await asyncio.gather(
                task,
                return_exceptions=True
            )


# 8. Failure after database commit, before acknowledgment

class CountingProvider(AsyncBaseProvider):

    def __init__(self):

        self.calls = 0

    async def complete(self, messages, tools):

        self.calls += 1

        return ModelResponse(
            content='{"sum": 5050}',
            finish_reason="stop",
            tool_calls=[]
        )


async def test_acknowledgment_failure(monkeypatch):

    async with database_case() as context:

        repository, queue, leases, create = context

        session = await create()

        session_id = session["session_id"]

        provider = CountingProvider()

        gateway = AsyncLLMGateway(
            provider=provider,
            max_attempts=1
        )

        worker = PersistentWorker(
            worker_id="test-worker",
            queue=queue,
            lease_manager=leases,
            repository=repository,
            gateways={"simulated": gateway},
            registry_factory=ToolRegistry
        )

        await queue.publish_once(session_id)

        jobs = await queue.receive(
            "test-worker",
            block_ms=0
        )

        assert len(jobs) == 1

        job = jobs[0]

        real_acknowledge = queue.acknowledge

        async def failed_acknowledge(message_id):

            raise ConnectionError(
                "Simulated acknowledgment failure"
            )

        monkeypatch.setattr(
            queue,
            "acknowledge",
            failed_acknowledge
        )

        with pytest.raises(ConnectionError):

            await worker.process(job)

        # PostgreSQL committed, but Redis did not acknowledge

        completed = await repository.get_session(
            session_id
        )

        assert completed["status"] == "completed"

        assert provider.calls == 1

        assert (
            await queue.snapshot()
        )["pending_jobs"] == 1

        monkeypatch.setattr(
            queue,
            "acknowledge",
            real_acknowledge
        )

        # Simulate redelivery of the same job

        assert await worker.process(job) == "acknowledged"

        assert provider.calls == 1

        assert await repository.get_session(
            session_id
        ) == completed

        assert (
            await queue.snapshot()
        )["pending_jobs"] == 0


class BlockingProvider(AsyncBaseProvider):

    def __init__(self):

        self.started = asyncio.Event()
        self.cancelled = asyncio.Event()

    async def complete(self, messages, tools):

        self.started.set()

        try:

            await asyncio.Event().wait()

        except asyncio.CancelledError:

            self.cancelled.set()

            raise


def create_cancellation_runtime(
    repository,
    queue,
    leases,
    provider
):

    gateways = {
        "simulated": AsyncLLMGateway(
            provider=provider
        )
    }

    runtime = HarnessRuntime(
        repository=repository,
        queue=queue,
        lease_manager=leases,
        gateways=gateways,
        sandbox_pool=AsyncSandboxPool(),
        registry_factory=ToolRegistry
    )

    worker = PersistentWorker(
        worker_id="cancellation-test-worker",
        repository=repository,
        queue=queue,
        lease_manager=leases,
        gateways=gateways,
        registry_factory=ToolRegistry
    )

    return runtime, worker


# 1. Cancel a queued session

async def test_cancel_queued_session():

    async with database_case() as context:

        repository, queue, leases, create = context

        provider = CountingProvider()

        runtime, worker = create_cancellation_runtime(
            repository,
            queue,
            leases,
            provider
        )

        session = await create()

        session_id = session["session_id"]

        await queue.publish_once(session_id)

        cancelled = await runtime.cancel_session(
            session_id
        )

        assert cancelled["status"] == "cancelled"

        # Repeated cancellation is idempotent

        repeated = await runtime.cancel_session(
            session_id
        )

        assert repeated == cancelled

        jobs = await queue.receive(
            worker.worker_id,
            block_ms=0
        )

        assert len(jobs) == 1

        assert await worker.process(
            jobs[0]
        ) == "acknowledged"

        assert provider.calls == 0

        assert (
            await queue.snapshot()
        )["pending_jobs"] == 0


# 2. Cancel a running session

async def test_cancel_running_session():

    async with database_case() as context:

        repository, queue, leases, create = context

        provider = BlockingProvider()

        runtime, worker = create_cancellation_runtime(
            repository,
            queue,
            leases,
            provider
        )

        session = await create()

        session_id = session["session_id"]

        await queue.publish_once(session_id)

        jobs = await queue.receive(
            worker.worker_id,
            block_ms=0
        )

        assert len(jobs) == 1

        task = asyncio.create_task(
            worker.process(jobs[0])
        )

        try:

            await asyncio.wait_for(
                provider.started.wait(),
                timeout=10
            )

            running = await repository.get_session(
                session_id
            )

            assert running["status"] == "running"

            cancelled = await runtime.cancel_session(
                session_id
            )

            assert cancelled["status"] == "cancelled"

            outcome = await asyncio.wait_for(
                task,
                timeout=10
            )

            assert outcome == "acknowledged"

            assert provider.cancelled.is_set()

            assert await repository.get_session(
                session_id
            ) == cancelled

            assert (
                await queue.snapshot()
            )["pending_jobs"] == 0

        finally:

            if not task.done():
                task.cancel()

            await asyncio.gather(
                task,
                return_exceptions=True
            )


# 3. Completed sessions cannot be cancelled

async def test_cancel_completed_session():

    async with database_case() as context:

        repository, queue, leases, create = context

        provider = CountingProvider()

        runtime, worker = create_cancellation_runtime(
            repository,
            queue,
            leases,
            provider
        )

        session = await create()

        session_id = session["session_id"]

        await queue.publish_once(session_id)

        jobs = await queue.receive(
            worker.worker_id,
            block_ms=0
        )

        assert len(jobs) == 1

        assert await worker.process(
            jobs[0]
        ) == "acknowledged"

        completed = await repository.get_session(
            session_id
        )

        assert completed["status"] == "completed"

        with pytest.raises(SessionConflictError):

            await runtime.cancel_session(
                session_id
            )

        assert await repository.get_session(
            session_id
        ) == completed
