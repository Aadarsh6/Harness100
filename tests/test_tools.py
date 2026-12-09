
import pytest
from jsonschema import ValidationError

from runtime.tools import ToolRegistry


@pytest.fixture
def registry():

    def multiply(a, b):
        return a * b

    registry = ToolRegistry()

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

    return registry


def test_valid_execution(registry):

    result = registry.execute(
        "multiply", {"a": 25, "b": 16}
    )

    assert result == 400


def test_invalid_argument_type(registry):

    with pytest.raises(ValidationError):
        registry.execute(
            "multiply", {"a": "hello", "b": 3}
        )


def test_missing_argument(registry):

    with pytest.raises(ValidationError):
        registry.execute("multiply", {"a": 25})


def test_extra_argument(registry):

    with pytest.raises(ValidationError):
        registry.execute(
            "multiply", {"a": 25, "b": 16, "c": 10}
        )


def test_unknown_tool(registry):

    with pytest.raises(ValueError):
        registry.execute("unknown", {})


def test_tool_schema(registry):

    schemas = registry.get_schemas()

    assert len(schemas) == 1
    assert schemas[0]["function"]["name"] == "multiply"
