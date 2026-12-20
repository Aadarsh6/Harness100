from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import pytest

import runtime.worker as worker_module

from runtime.worker import PersistentWorker


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "token,scenario",
    [
        (1, "normal"),
        (4, "normal"),
        (5, "exhausted"),
        (2, "configuration_error")
    ],
    ids=[
        "first-claim-allowed",
        "fourth-claim-allowed",
        "fifth-claim-blocked",
        "configuration-failure-counted"
    ]
)
async def test_execution_claim_limit(
    monkeypatch,
    token,
    scenario
):

    job = SimpleNamespace(
        session_id="session-1",
        message_id="job-1"
    )

    lease = object()

    queue = Mock()
    queue.acknowledge = AsyncMock()

    lease_manager = Mock()

    lease_manager.acquire = AsyncMock(
        return_value=lease
    )

    lease_manager.renew = AsyncMock(
        return_value=True
    )

    lease_manager.release = AsyncMock()

    repository = Mock()

    before = {
        "session_id": job.session_id,
        "status": (
            "queued" if token == 1 else "running"
        ),
        "version": 7,
        "fencing_token": token - 1,
        "completed_steps": 0 if token == 1 else 1,
        "provider_name": (
            None if token == 1 else "gemini"
        ),
        "agent_type": "calculator",
        "agent_version": 1
    }

    claimed = {
        **before,
        "status": "running",
        "version": 8,
        "fencing_token": token
    }

    terminal = {
        **claimed,
        "status": (
            "failed"
            if scenario == "exhausted"
            else "completed"
        )
    }

    repository.get_session = AsyncMock(
        side_effect=[before, terminal]
    )

    repository.claim_execution = AsyncMock(
        return_value=claimed
    )

    repository.fail_execution_limit = AsyncMock(
        return_value={
            **terminal,
            "result": {
                "status": "execution_claim_limit_exceeded"
            }
        }
    )

    # Heartbeat behavior is tested separately.
    # Execute the supervised operation directly here.

    async def execute_inline(
        lease_manager,
        lease,
        operation,
        **kwargs
    ):

        return await operation()

    monkeypatch.setattr(
        worker_module,
        "run_with_lease",
        execute_inline
    )

    worker = PersistentWorker(
        worker_id="worker-1",
        queue=queue,
        lease_manager=lease_manager,
        repository=repository,
        gateways={},
        registry_factory=Mock()
    )

    worker._create_provider = Mock(
        return_value=Mock()
    )

    worker._create_registry = Mock(
        return_value=Mock()
    )

    worker._run_cancellable = AsyncMock()

    if scenario == "configuration_error":

        worker._create_registry.side_effect = (
            KeyError("Missing agent profile")
        )

        with pytest.raises(KeyError):

            await worker.process(job)

        repository.claim_execution.assert_awaited_once()

        queue.acknowledge.assert_not_awaited()

        lease_manager.release.assert_awaited_once_with(
            lease
        )

        return

    result = await worker.process(job)

    assert result == "acknowledged"

    if scenario == "exhausted":

        worker._create_provider.assert_not_called()

        worker._create_registry.assert_not_called()

        worker._run_cancellable.assert_not_awaited()

        repository.fail_execution_limit.assert_awaited_once_with(
            session_id=job.session_id,
            expected_version=8,
            completed_steps=claimed["completed_steps"],
            fencing_token=token,
            max_claims=4
        )

    else:

        worker._run_cancellable.assert_awaited_once()

        repository.fail_execution_limit.assert_not_awaited()

    queue.acknowledge.assert_awaited_once_with(
        job.message_id
    )

    lease_manager.release.assert_awaited_once_with(
        lease
    )