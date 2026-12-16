
from unittest.mock import Mock

from agents.calculator import create_calculator_profile
from agents.registry import create_agent_profiles

from sandbox.pool import AsyncSandboxPool


def test_calculator_profile_metadata():

    pool = Mock(spec=AsyncSandboxPool)

    profile = create_calculator_profile(pool)

    assert profile.name == "calculator"
    assert profile.version == 1
    assert profile.default_instructions


def test_calculator_profile_exposes_expected_tool():

    pool = Mock(spec=AsyncSandboxPool)

    profile = create_calculator_profile(pool)

    registry = profile.create_registry()

    schemas = registry.get_schemas()

    names = [
        schema["function"]["name"]
        for schema in schemas
    ]

    assert names == ["calculate_sum"]


def test_calculator_creates_independent_registries():

    pool = Mock(spec=AsyncSandboxPool)

    profile = create_calculator_profile(pool)

    assert (
        profile.create_registry()
        is not profile.create_registry()
    )


def test_builtin_profile_registration():

    pool = Mock(spec=AsyncSandboxPool)

    profiles = create_agent_profiles(pool)

    profile = profiles.get("calculator", 1)

    assert profile.name == "calculator"

    assert len(profiles.list_profiles()) == 1
