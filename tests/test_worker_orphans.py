from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from coordination.heartbeat import LeaseLostError
from runtime.worker import PersistentWorker


@pytest.fixture
def worker_case(monkeypatch):

    repository = AsyncMock()

    queue = AsyncMock()

    lease_manager = AsyncMock()

    lease = object()

    lease_manager.acquire.return_value = lease
    lease_manager.renew.return_value = True

    registry_factory = Mock()

    # Isolate acknowledgment behaviour from
    # heartbeat timing.

    async def execute_operation(
        *args,
        operation,
        **kwargs
    ):

        return await operation()

    monkeypatch.setattr(
        "runtime.worker.run_with_lease",
        execute_operation
    )

    worker = PersistentWorker(
        worker_id="test-worker",
        queue=queue,
        lease_manager=lease_manager,
        repository=repository,
        gateways={},
        registry_factory=registry_factory
    )

    job = SimpleNamespace(
        session_id="orphan-session",
        message_id="1234-0"
    )

    return worker, job, lease


@pytest.mark.asyncio
async def test_orphaned_job_acknowledged(worker_case):

    worker, job, lease = worker_case

    worker.repository.get_session.return_value = None

    result = await worker.process(job)

    assert result == "acknowledged"

    assert worker.repository.get_session.await_count == 2

    worker.queue.acknowledge.assert_awaited_once_with(
        job.message_id
    )

    worker.repository.claim_execution.assert_not_awaited()

    worker.registry_factory.assert_not_called()

    worker.lease_manager.release.assert_awaited_once_with(
        lease
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fail_second_lookup",
    [False, True]
)
async def test_database_failure_preserves_job(
    worker_case,
    fail_second_lookup
):

    worker, job, lease = worker_case

    error = ConnectionError("Database unavailable")

    if fail_second_lookup:

        worker.repository.get_session.side_effect = [
            None,
            error
        ]

    else:

        worker.repository.get_session.side_effect = error

    with pytest.raises(ConnectionError):

        await worker.process(job)

    worker.queue.acknowledge.assert_not_awaited()

    worker.repository.claim_execution.assert_not_awaited()

    worker.lease_manager.release.assert_awaited_once_with(
        lease
    )


@pytest.mark.asyncio
async def test_unfinished_session_not_acknowledged(
    worker_case
):

    worker, job, lease = worker_case

    worker.repository.get_session.side_effect = [
        None,
        {"status": "queued"}
    ]

    with pytest.raises(
        RuntimeError,
        match="Cannot acknowledge unfinished session"
    ):

        await worker.process(job)

    worker.queue.acknowledge.assert_not_awaited()

    worker.lease_manager.release.assert_awaited_once_with(
        lease
    )


@pytest.mark.asyncio
async def test_lease_loss_prevents_orphan_acknowledgment(
    worker_case
):

    worker, job, lease = worker_case

    worker.repository.get_session.return_value = None

    worker.lease_manager.renew.return_value = False

    with pytest.raises(LeaseLostError):

        await worker.process(job)

    worker.queue.acknowledge.assert_not_awaited()

    worker.lease_manager.release.assert_awaited_once_with(
        lease
    )