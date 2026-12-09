
import json
from unittest.mock import Mock
from types import SimpleNamespace

from runtime.tools import ToolRegistry
from runtime.harness import Harness
from gateway.providers.groq_provider import GroqProvider


# ==========================================
# Mock helpers
# ==========================================

def create_harness(output, finish_reason="stop"):

    client = Mock()

    message = SimpleNamespace(
        content=output,
        tool_calls=None
    )

    choice = SimpleNamespace(
        message=message,
        finish_reason=finish_reason
    )

    client.chat.completions.create.return_value = (
        SimpleNamespace(choices=[choice])
    )

    provider = GroqProvider(
        client=client,
        model="mock-model"
    )

    return Harness(
        provider=provider,
        registry=ToolRegistry()
    )


def mock_response(content=None, tool_calls=None):

    message = SimpleNamespace(
        content=content,
        tool_calls=tool_calls
    )

    choice = SimpleNamespace(
        message=message,
        finish_reason="tool_calls" if tool_calls else "stop"
    )

    return SimpleNamespace(choices=[choice])


def mock_tool_call(call_id, name, arguments):

    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(
            name=name,
            arguments=json.dumps(arguments)
        )
    )


# ==========================================
# Final response and verification tests
# ==========================================

def test_finished_without_verifier():

    harness = create_harness("400")

    result = harness.run(
        "Multiply 25 by 16",
        "Solve math"
    )

    assert result["status"] == "finished"
    assert result["output"] == "400"


def test_successful_verification():

    harness = create_harness("400")

    result = harness.run(
        "Multiply 25 by 16",
        "Solve math",
        verifier=lambda output: output == "400"
    )

    assert result["status"] == "verified"


def test_failed_verification():

    harness = create_harness("500")

    result = harness.run(
        "Multiply 25 by 16",
        "Solve math",
        verifier=lambda output: output == "400"
    )

    assert result["status"] == "verification_failed"


def test_incomplete_response():

    harness = create_harness(
        "Partial answer",
        finish_reason="length"
    )

    result = harness.run(
        "Solve task",
        "Follow instructions"
    )

    assert result["status"] == "incomplete"


def test_verifier_exception():

    harness = create_harness("400")

    def broken_verifier(output):
        raise ValueError("Verification error")

    result = harness.run(
        "Solve task",
        "Follow instructions",
        verifier=broken_verifier
    )

    assert result["status"] == "verification_error"


# ==========================================
# Agent execution loop tests
# ==========================================

def test_multi_step_execution():

    client = Mock()
    registry = ToolRegistry()

    def multiply(a, b):
        return a * b

    registry.register(
        function=multiply,
        description="Multiply two integers",
        parameters={
            "type": "object",
            "properties": {
                "a": {"type": "integer"},
                "b": {"type": "integer"}
            },
            "required": ["a", "b"],
            "additionalProperties": False
        }
    )

    client.chat.completions.create.side_effect = [
        mock_response(
            tool_calls=[
                mock_tool_call(
                    "call_1",
                    "multiply",
                    {"a": 25, "b": 16}
                )
            ]
        ),
        mock_response(content="400")
    ]

    provider = GroqProvider(
        client=client,
        model="mock-model"
    )

    harness = Harness(
        provider=provider,
        registry=registry
    )

    result = harness.run(
        "Multiply 25 by 16",
        "Use tools"
    )

    assert result["status"] == "finished"
    assert result["output"] == "400"
    assert result["steps"] == 2

    assert client.chat.completions.create.call_count == 2

    messages = (
        client.chat.completions.create.call_args.kwargs["messages"]
    )

    assert messages[-1]["role"] == "tool"
    assert messages[-1]["tool_call_id"] == "call_1"
    assert json.loads(messages[-1]["content"]) == 400


def test_max_steps_enforced():

    client = Mock()

    client.chat.completions.create.side_effect = [
        mock_response(
            tool_calls=[
                mock_tool_call(
                    f"call_{step}",
                    "unknown_tool",
                    {}
                )
            ]
        )
        for step in range(1, 4)
    ]

    provider = GroqProvider(
        client=client,
        model="mock-model"
    )

    harness = Harness(
        provider=provider,
        registry=ToolRegistry(),
        max_steps=3
    )

    result = harness.run(
        "Complete task",
        "Use tools"
    )

    assert result["status"] == "max_steps_reached"
    assert result["steps"] == 3
    assert result["output"] is None

    assert client.chat.completions.create.call_count == 3


def test_context_isolation():

    harness = create_harness("Done")

    harness.run(
        "First task",
        "First instructions"
    )

    harness.run(
        "Second task",
        "Second instructions"
    )

    calls = (
        harness.provider.client.chat.completions.create.call_args_list
    )

    first_messages = calls[0].kwargs["messages"]
    second_messages = calls[1].kwargs["messages"]

    assert first_messages is not second_messages

    assert len(first_messages) == 2
    assert len(second_messages) == 2

    assert first_messages[0]["content"] == "First instructions"
    assert first_messages[1]["content"] == "First task"

    assert second_messages[0]["content"] == "Second instructions"
    assert second_messages[1]["content"] == "Second task"



def test_provider_failure():

    from gateway.errors import ProviderError

    provider = Mock()

    provider.complete.side_effect = ProviderError(
        "server_error",
        retryable=True
    )

    harness = Harness(
        provider=provider,
        registry=ToolRegistry()
    )

    result = harness.run("Complete task", "Use tools")

    assert result["status"] == "provider_error"
    assert result["error"] == "server_error"
    assert result["output"] is None
    assert result["steps"] == 1