
from runtime.agent_profiles import AgentProfile
from runtime.tools import ToolRegistry

from sandbox.pool import AsyncSandboxPool

from tools.computation import create_computation_tool


def create_calculator_registry(
    sandbox_pool: AsyncSandboxPool
) -> ToolRegistry:

    registry = ToolRegistry()

    registry.register(
        function=create_computation_tool(sandbox_pool),
        description="Calculate the sum of integers from zero to a given number.",
        parameters={
            "type": "object",
            "properties": {
                "number": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 1_000_000
                }
            },
            "required": ["number"],
            "additionalProperties": False
        }
    )

    return registry


def create_calculator_profile(
    sandbox_pool: AsyncSandboxPool
) -> AgentProfile:

    return AgentProfile(
        name="calculator",
        version=1,
        description="Perform isolated mathematical computations.",
        default_instructions=(
            "Use the available calculation tools when needed. "
            "Return accurate and concise results."
        ),
        registry_factory=lambda: create_calculator_registry(
            sandbox_pool
        )
    )
