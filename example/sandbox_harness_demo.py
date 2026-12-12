
import asyncio
import json
import time

from gateway.base import (
    AsyncBaseProvider,
    ModelResponse,
    ToolCall
)

from gateway.async_gateway import AsyncLLMGateway

from runtime.tools import ToolRegistry
from runtime.async_harness import AsyncHarness

from sandbox.pool import AsyncSandboxPool

from tools.computation import create_computation_tool


# 1. Deterministic simulated LLM

class SimulatedProvider(AsyncBaseProvider):

    def __init__(self):

        self.tool_result = None

    async def complete(self, messages, tools):

        tool_messages = [
            message
            for message in messages
            if message["role"] == "tool"
        ]

        # First response: request computation

        if not tool_messages:

            return ModelResponse(
                content=None,
                finish_reason="tool_calls",
                tool_calls=[
                    ToolCall(
                        id="call_1",
                        name="calculate_sum",
                        arguments=json.dumps({
                            "number": 100
                        })
                    )
                ]
            )

        # Second response: interpret actual tool result

        result = json.loads(
            tool_messages[-1]["content"]
        )

        self.tool_result = result

        if result.get("status") != "success":

            return ModelResponse(
                content="Computation failed",
                finish_reason="stop",
                tool_calls=[]
            )

        return ModelResponse(
            content=json.dumps({
                "sum": int(result["stdout"].strip())
            }),
            finish_reason="stop",
            tool_calls=[]
        )


# 2. Create registered tools

def create_registry(pool):

    registry = ToolRegistry()

    registry.register(
        function=create_computation_tool(pool),

        description=(
            "Calculate the sum of integers "
            "from zero to the given number."
        ),

        parameters={
            "type": "object",

            "properties": {
                "number": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 1000000
                }
            },

            "required": ["number"],

            "additionalProperties": False
        }
    )

    return registry


# 3. Deterministic verification

def verify(output):

    return json.loads(output) == {
        "sum": 5050
    }


# 4. Connect the infrastructure

async def main():

    pool = AsyncSandboxPool(
        max_concurrency=2,
        max_queue_size=5
    )

    provider = SimulatedProvider()

    gateway = AsyncLLMGateway(
        provider=provider,
        max_concurrency=2
    )

    registry = create_registry(pool)

    harness = AsyncHarness(
        provider=gateway,
        registry=registry,
        max_steps=5
    )

    start = time.perf_counter()

    result = await harness.run(
        task="Calculate the sum of integers from 0 to 100",

        instructions=(
            "Use the calculate_sum tool "
            "and return a JSON result."
        ),

        verifier=verify
    )

    elapsed = time.perf_counter() - start

    print("\n--- Agent Result ---")

    print(json.dumps(
        result,
        indent=4
    ))

    print("\n--- Sandbox Metrics ---")

    print(json.dumps(
        pool.snapshot(),
        indent=4
    ))

    print("\n--- Gateway Metrics ---")

    print(json.dumps(
        gateway.get_metrics(),
        indent=4
    ))

    print(f"\nElapsed: {elapsed:.2f}s")

    # 5. Verify complete execution pipeline

    assert result["status"] == "verified"

    assert result["steps"] == 2

    assert json.loads(result["output"]) == {
        "sum": 5050
    }

    assert provider.tool_result is not None

    assert provider.tool_result["status"] == "success"

    assert provider.tool_result["exit_code"] == 0

    assert provider.tool_result["stdout"].strip() == "5050"

    assert pool.completed == 1

    assert pool.active == 0

    assert pool.admitted == 0

    assert pool.result_counts == {
        "success": 1
    }

    assert gateway.get_metrics()["total_attempts"] == 2

    print("\n[TEST] Sandbox harness integration passed")


if __name__ == "__main__":

    asyncio.run(main())
