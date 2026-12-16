
import pytest

from dataclasses import FrozenInstanceError

from runtime.agent_profiles import (
    AgentProfile,
    AgentProfileRegistry
)

from runtime.tools import ToolRegistry


def make_profile(
    name="calculator",
    version=1
):

    return AgentProfile(
        name=name,
        version=version,
        description="Test agent",
        default_instructions="Use available tools.",
        registry_factory=ToolRegistry
    )


def test_register_and_get_profile():

    registry = AgentProfileRegistry()

    profile = make_profile()

    registry.register(profile)

    assert registry.get("calculator", 1) is profile


def test_multiple_profile_types():

    registry = AgentProfileRegistry()

    calculator = make_profile("calculator")

    research = make_profile("research")

    registry.register(calculator)
    registry.register(research)

    assert registry.get("calculator", 1) is calculator
    assert registry.get("research", 1) is research


def test_multiple_profile_versions():

    registry = AgentProfileRegistry()

    version_one = make_profile("research", 1)
    version_two = make_profile("research", 2)

    registry.register(version_one)
    registry.register(version_two)

    assert registry.get("research", 1) is version_one
    assert registry.get("research", 2) is version_two


def test_duplicate_profile_rejected():

    registry = AgentProfileRegistry()

    registry.register(make_profile())

    with pytest.raises(ValueError):

        registry.register(make_profile())


def test_unknown_profile_rejected():

    registry = AgentProfileRegistry()

    with pytest.raises(KeyError):

        registry.get("unknown", 1)


def test_unknown_version_rejected():

    registry = AgentProfileRegistry()

    registry.register(make_profile())

    with pytest.raises(KeyError):

        registry.get("calculator", 2)


def test_factory_creates_independent_registries():

    profile = make_profile()

    first = profile.create_registry()
    second = profile.create_registry()

    assert isinstance(first, ToolRegistry)
    assert isinstance(second, ToolRegistry)

    assert first is not second


def test_list_profiles():

    registry = AgentProfileRegistry()

    first = make_profile("calculator")
    second = make_profile("research")

    registry.register(first)
    registry.register(second)

    assert registry.list_profiles() == [
        first,
        second
    ]


def test_profile_is_immutable():

    profile = make_profile()

    with pytest.raises(FrozenInstanceError):

        profile.version = 2


def test_invalid_profile_version():

    with pytest.raises(ValueError):

        make_profile(version=0)
