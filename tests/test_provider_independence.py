from gateway.base import BaseProvider, ModelResponse
from gateway.gateway import LLMGateway
from runtime.harness import Harness
from runtime.tools import ToolRegistry


class LocalTestProvider(BaseProvider):

    def complete(self, messages, tools):

        return ModelResponse(
            content="400",
            finish_reason="stop",
            tool_calls=[]
        )


def test_provider_independence():

    provider = LocalTestProvider()

    gateway = LLMGateway(provider=provider)

    harness = Harness(
        provider=gateway,
        registry=ToolRegistry()
    )

    result = harness.run(
        task="Multiply 25 by 16",
        instructions="Solve math",
        verifier=lambda output: output == "400"
    )

    assert result["status"] == "verified"
    assert result["output"] == "400"

    metrics = gateway.get_metrics()

    assert metrics["total_attempts"] == 1
    assert metrics["successful_attempts"] == 1