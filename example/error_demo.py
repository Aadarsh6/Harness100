from runtime.tools import ToolRegistry
from runtime.harness import Harness


def divide(a, b):
    return a / b


registry = ToolRegistry()

registry.register(
    function=divide,
    description="Divide two numbers",
    parameters={
        "type": "object",
        "properties": {
            "a": {"type": "number"},
            "b": {"type": "number"}
        },
        "required": ["a", "b"]
    }
)

harness = Harness(
    client=None,
    model=None,
    registry=registry
)


print("Test 1: Valid execution")
print(harness._execute_tool("divide", '{"a":10,"b":2}'))

print("\nTest 2: Division by zero")
print(harness._execute_tool("divide", '{"a":10,"b":0}'))

print("\nTest 3: Invalid JSON")
print(harness._execute_tool("divide", '{"a":10'))

print("\nTest 4: Unknown tool")
print(harness._execute_tool("unknown", '{}'))

print("\nTest 5: Missing argument")
print(harness._execute_tool("divide", '{"a":10}'))