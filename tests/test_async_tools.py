
import asyncio

import pytest

from jsonschema.exceptions import ValidationError

from runtime.tools import ToolRegistry


def create_registry(function):

    registry = ToolRegistry()

    registry.register(
        function=function,
        description="Calculate square",
        parameters={
            "type": "object",
            "properties": {
                "number": {
                    "type": "integer"
                }
            },
            "required": ["number"],
            "additionalProperties": False
        }
    )

    return registry


# 1. Synchronous tool compatibility

@pytest.mark.asyncio
async def test_sync_tool():

    def square(number):

        return number ** 2

    registry = create_registry(square)

    result = await registry.execute_async(
        "square",
        {"number": 5}
    )

    assert result == 25

    assert registry.execute(
        "square",
        {"number": 5}
    ) == 25


# 2. Asynchronous tool execution

@pytest.mark.asyncio
async def test_async_tool():

    async def square(number):

        await asyncio.sleep(0)

        return number ** 2

    registry = create_registry(square)

    result = await registry.execute_async(
        "square",
        {"number": 6}
    )

    assert result == 36


# 3. Function returning an awaitable

@pytest.mark.asyncio
async def test_awaitable_result():

    async def calculate(number):

        return number ** 2

    def square(number):

        return calculate(number)

    registry = create_registry(square)

    result = await registry.execute_async(
        "square",
        {"number": 7}
    )

    assert result == 49


# 4. Validation before asynchronous execution

@pytest.mark.asyncio
async def test_async_tool_validation():

    executed = False

    async def square(number):

        nonlocal executed

        executed = True

        return number ** 2

    registry = create_registry(square)

    with pytest.raises(ValidationError):

        await registry.execute_async(
            "square",
            {"number": "invalid"}
        )

    assert executed is False


# 5. Asynchronous tool exceptions

@pytest.mark.asyncio
async def test_async_tool_exception():

    async def square(number):

        raise RuntimeError("Tool failed")

    registry = create_registry(square)

    with pytest.raises(
        RuntimeError,
        match="Tool failed"
    ):

        await registry.execute_async(
            "square",
            {"number": 5}
        )


# 6. Cancellation propagation

@pytest.mark.asyncio
async def test_async_tool_cancellation():

    started = asyncio.Event()
    cleaned_up = asyncio.Event()

    async def square(number):

        started.set()

        try:

            await asyncio.Event().wait()

        finally:

            cleaned_up.set()

    registry = create_registry(square)

    task = asyncio.create_task(
        registry.execute_async(
            "square",
            {"number": 5}
        )
    )

    await asyncio.wait_for(
        started.wait(),
        timeout=1
    )

    task.cancel()

    with pytest.raises(asyncio.CancelledError):

        await task

    assert cleaned_up.is_set()


# 7. Unknown tool

@pytest.mark.asyncio
async def test_unknown_async_tool():

    registry = ToolRegistry()

    with pytest.raises(ValueError):

        await registry.execute_async(
            "unknown_tool",
            {}
        )
