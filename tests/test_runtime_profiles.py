
import pytest

from uuid import uuid4
from unittest.mock import AsyncMock, Mock

from runtime.service import HarnessRuntime

from runtime.agent_profiles import (
    AgentProfile,
    AgentProfileRegistry
)

from runtime.tools import ToolRegistry


def make_runtime(use_profiles=True):

    repository = Mock()

    repository.create_session = AsyncMock(
        return_value={
            "session_id": uuid4(),
            "status": "queued"
        }
    )

    queue = Mock()

    queue.publish_once = AsyncMock(
        return_value=("123-0", True)
    )

    profiles = None

    if use_profiles:

        profiles = AgentProfileRegistry()

        for name, version in [
            ("calculator", 1),
            ("research", 2)
        ]:

            profiles.register(
                AgentProfile(
                    name=name,
                    version=version,
                    description="Test profile",
                    default_instructions=(
                        f"Default instructions for {name}"
                    ),
                    registry_factory=ToolRegistry
                )
            )

    runtime = HarnessRuntime(
        repository=repository,
        queue=queue,
        lease_manager=Mock(),
        gateways={},
        registry_factory=(
            None if use_profiles else ToolRegistry
        ),
        sandbox_pool=Mock(),
        profiles=profiles
    )

    # Simulate an available runtime.
    # No real workers or network services are started.

    runtime.state = "running"

    return runtime, repository, queue


@pytest.mark.asyncio
async def test_submit_explicit_profile():

    runtime, repository, queue = make_runtime()

    await runtime.submit(
        task="Research task",
        instructions="Find relevant papers",
        max_steps=5,
        agent_type="research",
        agent_version=2
    )

    repository.create_session.assert_awaited_once_with(
        task="Research task",
        instructions="Find relevant papers",
        max_steps=5,
        agent_type="research",
        agent_version=2
    )

    queue.publish_once.assert_awaited_once()


@pytest.mark.asyncio
async def test_submit_default_profile():

    runtime, repository, queue = make_runtime()

    await runtime.submit(task="Calculate something")

    repository.create_session.assert_awaited_once_with(
        task="Calculate something",
        instructions="Default instructions for calculator",
        max_steps=10,
        agent_type="calculator",
        agent_version=1
    )

    queue.publish_once.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "agent_type, agent_version",
    [
        ("unknown", 1),
        ("research", 99)
    ]
)
async def test_unknown_profile_rejected(
    agent_type,
    agent_version
):

    runtime, repository, queue = make_runtime()

    with pytest.raises(ValueError):

        await runtime.submit(
            task="Test",
            agent_type=agent_type,
            agent_version=agent_version
        )

    repository.create_session.assert_not_awaited()

    queue.publish_once.assert_not_awaited()


@pytest.mark.asyncio
async def test_legacy_submission_supported():

    runtime, repository, queue = make_runtime(
        use_profiles=False
    )

    await runtime.submit(
        task="Calculate sum",
        instructions="Use calculation tools"
    )

    repository.create_session.assert_awaited_once_with(
        task="Calculate sum",
        instructions="Use calculation tools",
        max_steps=10,
        agent_type="calculator",
        agent_version=1
    )

    queue.publish_once.assert_awaited_once()


@pytest.mark.asyncio
async def test_legacy_submission_rejects_research():

    runtime, repository, queue = make_runtime(
        use_profiles=False
    )

    with pytest.raises(ValueError):

        await runtime.submit(
            task="Research task",
            agent_type="research",
            agent_version=1
        )

    repository.create_session.assert_not_awaited()

    queue.publish_once.assert_not_awaited()
