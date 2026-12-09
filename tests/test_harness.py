
from unittest.mock import Mock
from types import SimpleNamespace

from runtime.tools import ToolRegistry
from runtime.harness import Harness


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

    return Harness(
        client=client,
        model="mock-model",
        registry=ToolRegistry()
    )


def test_finished_without_verifier():

    harness = create_harness("400")

    result = harness.run("Multiply 25 by 16", "Solve math")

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

    result = harness.run("Solve task", "Follow instructions")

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
