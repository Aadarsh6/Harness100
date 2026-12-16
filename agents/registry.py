
from agents.calculator import create_calculator_profile

from runtime.agent_profiles import AgentProfileRegistry

from sandbox.pool import AsyncSandboxPool


def create_agent_profiles(
    sandbox_pool: AsyncSandboxPool
) -> AgentProfileRegistry:

    profiles = AgentProfileRegistry()

    profiles.register(
        create_calculator_profile(sandbox_pool)
    )

    return profiles
