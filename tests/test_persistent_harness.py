
import asyncio
import os
import json

from contextlib import asynccontextmanager

import pytest

from gateway.base import (
    AsyncBaseProvider,
    ModelResponse,
    ToolCall
)

from gateway.errors import ProviderError
from gateway.async_gateway import AsyncLLMGateway
from gateway.async_failover import AsyncSessionFailoverProvider

from persistence.database import database_pool
from persistence.session_repository import SessionRepository

from runtime.tools import ToolRegistry
from runtime.persistent_harness import PersistentAsyncHarness


pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_DB_TESTS") != "1",
        reason="PostgreSQL integration tests disabled"
    )
]


class ScriptedProvider(AsyncBaseProvider):

    def __init__(self, responses):

        self.responses = list(responses)

    async def complete(self, messages, tools):

        response = self.responses.pop(0)

        if isinstance(response, BaseException):
            raise response

        return response


def final_response(finish_reason="stop"):

    return ModelResponse(
        content='{"sum": 5050}',
        finish_reason=finish_reason,
        tool_calls=[]
    )


def tool_response():

    return ModelResponse(
        content=None,
        finish_reason="tool_calls",
        tool_calls=[
            ToolCall(
                id="call_1",
                name="calculate_sum",
                arguments='{"number": 100}'
            )
        ]
    )


def calculate_sum(number):

    return {"sum": sum(range(number + 1))}


def broken_verifier(output):

    raise RuntimeError("Verifier failure")


@asynccontextmanager
async def session_case(responses, max_steps=5):

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        session = await repository.create_session(
            task="Calculate sum",
            instructions="Use available tools",
            max_steps=max_steps
        )

        session_id = session["session_id"]

        try:

            registry = ToolRegistry()

            registry.register(
                function=calculate_sum,
                description="Calculate a sum",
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

            gateway = AsyncLLMGateway(
                provider=ScriptedProvider(responses),
                max_attempts=1
            )

            provider = AsyncSessionFailoverProvider({
                "simulated": gateway
            })

            harness = PersistentAsyncHarness(
                provider=provider,
                registry=registry,
                repository=repository
            )

            yield repository, session_id, harness

        finally:

            await pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )


@pytest.mark.parametrize(
    "finish_reason,verifier,outcome,db_status",
    [
        ("stop", None, "finished", "completed"),

        (
            "stop",
            lambda output: False,
            "verification_failed",
            "completed"
        ),

        (
            "stop",
            broken_verifier,
            "verification_error",
            "completed"
        ),

        ("length", None, "incomplete", "failed")
    ]
)
async def test_terminal_outcomes(
    finish_reason,
    verifier,
    outcome,
    db_status
):

    async with session_case([
        final_response(finish_reason)
    ]) as (repository, session_id, harness):

        result = await harness.run_session(
            session_id,
            verifier=verifier
        )

        stored = await repository.get_session(
            session_id
        )

        assert result["status"] == outcome
        assert stored["status"] == db_status
        assert stored["result"] == result
        assert stored["completed_steps"] == 1
        assert stored["version"] == 2


async def test_step_budget_exhaustion():

    async with session_case(
        [tool_response()],
        max_steps=1
    ) as (repository, session_id, harness):

        result = await harness.run_session(
            session_id
        )

        stored = await repository.get_session(
            session_id
        )

        assert result["status"] == "max_steps_reached"
        assert stored["status"] == "failed"
        assert stored["completed_steps"] == 1
        assert stored["version"] == 2
        assert stored["result"] == result

        tool_result = json.loads(
            stored["messages"][-1]["content"]
        )

        assert tool_result == {"sum": 5050}


@pytest.mark.parametrize(
    "completed_first_step",
    [False, True]
)
async def test_provider_failure(
    completed_first_step
):

    responses = []

    if completed_first_step:
        responses.append(tool_response())

    responses.append(
        ProviderError(
            "http_401",
            retryable=False
        )
    )

    async with session_case(
        responses
    ) as (repository, session_id, harness):

        result = await harness.run_session(
            session_id
        )

        stored = await repository.get_session(
            session_id
        )

        committed = int(completed_first_step)

        assert result["status"] == "provider_error"
        assert result["error"] == "http_401"

        assert result["steps"] == committed + 1
        assert stored["completed_steps"] == committed
        assert stored["version"] == committed + 2
        assert stored["status"] == "failed"
        assert stored["result"] == result

        assert stored["provider_name"] == (
            "simulated"
            if completed_first_step
            else None
        )

        assert len(stored["messages"]) == (
            4 if completed_first_step else 2
        )


async def test_interruption_preserves_checkpoint():

    async with session_case([
        tool_response(),
        asyncio.CancelledError()
    ]) as (repository, session_id, harness):

        with pytest.raises(asyncio.CancelledError):

            await harness.run_session(session_id)

        stored = await repository.get_session(
            session_id
        )

        assert stored["status"] == "running"
        assert stored["completed_steps"] == 1
        assert stored["version"] == 2
        assert stored["provider_name"] == "simulated"
        assert stored["result"] is None

        assert len(stored["messages"]) == 4

        assert json.loads(
            stored["messages"][-1]["content"]
        ) == {"sum": 5050}
