
from runtime.tools import ToolRegistry
import json


def multiply(a: int, b: int):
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
        "required": ["a", "b"]
    }
)

print("Registered tools:")
print(json.dumps(registry.get_schemas(), indent=2))

result = registry.execute(
    name="multiply",
    arguments={"a": 25, "b": 16}
)

print("Result:", result)
