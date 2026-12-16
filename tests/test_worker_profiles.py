
import pytest

from unittest.mock import Mock

from runtime.worker import PersistentWorker

from runtime.agent_profiles import (
    AgentProfile,
    AgentProfileRegistry
)

from runtime.tools import ToolRegistry


def make_worker(profiles=None, factory=None):

    return PersistentWorker(
        worker_id="test-worker",
        queue=None,
        lease_manager=None,
        repository=None,
        gateways={},
        registry_factory=factory,
        profiles=profiles
    )


def make_profile(name, version, factory):

    return AgentProfile(
        name=name,
        version=version,
        description="Test profile",
        default_instructions="Use available tools.",
        registry_factory=factory
    )


def test_worker_selects_correct_profile_version():

    profiles = AgentProfileRegistry()

    first_registry = ToolRegistry()
    second_registry = ToolRegistry()

    first_factory = Mock(return_value=first_registry)
    second_factory = Mock(return_value=second_registry)

    profiles.register(
        make_profile("research", 1, first_factory)
    )

    profiles.register(
        make_profile("research", 2, second_factory)
    )

    worker = make_worker(profiles=profiles)

    registry = worker._create_registry({
        "agent_type": "research",
        "agent_version": 2
    })

    assert registry is second_registry

    second_factory.assert_called_once()

    first_factory.assert_not_called()


def test_worker_creates_independent_registries():

    profiles = AgentProfileRegistry()

    profiles.register(
        make_profile("calculator", 1, ToolRegistry)
    )

    worker = make_worker(profiles=profiles)

    session = {
        "agent_type": "calculator",
        "agent_version": 1
    }

    assert (
        worker._create_registry(session)
        is not worker._create_registry(session)
    )


def test_unknown_profile_does_not_fall_back():

    profiles = AgentProfileRegistry()

    legacy_factory = Mock()

    worker = make_worker(
        profiles=profiles,
        factory=legacy_factory
    )

    with pytest.raises(KeyError):

        worker._create_registry({
            "agent_type": "unknown",
            "agent_version": 1
        })

    legacy_factory.assert_not_called()


def test_legacy_factory_supported():

    registry = ToolRegistry()

    factory = Mock(return_value=registry)

    worker = make_worker(factory=factory)

    assert worker._create_registry({
        "agent_type": "calculator",
        "agent_version": 1
    }) is registry

    factory.assert_called_once()


def test_legacy_factory_rejects_other_profiles():

    factory = Mock()

    worker = make_worker(factory=factory)

    with pytest.raises(ValueError):

        worker._create_registry({
            "agent_type": "research",
            "agent_version": 1
        })

    factory.assert_not_called()


def test_worker_requires_registry_configuration():

    with pytest.raises(ValueError):

        make_worker()
