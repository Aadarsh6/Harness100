
import os

import pytest

from dotenv import load_dotenv

from persistence.database import database_pool
from persistence.session_repository import (
    SessionRepository,
    SessionConflictError
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Database integration tests disabled"
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile_fields, expected_type, expected_version",
    [
        ({}, "calculator", 1),
        (
            {
                "agent_type": "research",
                "agent_version": 2
            },
            "research",
            2
        )
    ]
)
async def test_profile_persistence(
    profile_fields,
    expected_type,
    expected_version
):

    load_dotenv()

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        session = await repository.create_session(
            task="Profile persistence test",
            instructions="Test instructions",
            **profile_fields
        )

        session_id = session["session_id"]

        try:

            stored = await repository.get_session(
                session_id
            )

            assert stored["agent_type"] == expected_type

            assert stored["agent_version"] == expected_version

            claimed = await repository.claim_execution(
                session_id=session_id,
                expected_version=stored["version"]
            )

            assert claimed["agent_type"] == expected_type

            assert claimed["agent_version"] == expected_version

        finally:

            await pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile_fields",
    [
        {"agent_type": ""},
        {"agent_version": 0},
        {"agent_version": True}
    ]
)
async def test_invalid_profile_rejected(profile_fields):

    repository = SessionRepository(None)

    with pytest.raises(ValueError):

        await repository.create_session(
            task="Test",
            instructions="Test",
            **profile_fields
        )

@pytest.mark.asyncio
async def test_execution_claim_limit_persistence():

    load_dotenv()

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        session = await repository.create_session(
            task="Execution claim limit test",
            instructions="Use available tools",
            max_steps=5
        )

        session_id = session["session_id"]

        try:

            for expected_token in range(1, 6):

                session = await repository.claim_execution(
                    session_id=session_id,
                    expected_version=session["version"]
                )

                assert session["fencing_token"] == expected_token

            original_messages = session["messages"]

            # Stale ownership must not terminate the session.

            with pytest.raises(SessionConflictError):

                await repository.fail_execution_limit(
                    session_id=session_id,
                    expected_version=session["version"],
                    completed_steps=session["completed_steps"],
                    fencing_token=6,
                    max_claims=4
                )

            failed = await repository.fail_execution_limit(
                session_id=session_id,
                expected_version=session["version"],
                completed_steps=session["completed_steps"],
                fencing_token=session["fencing_token"],
                max_claims=4
            )

            assert failed["status"] == "failed"

            assert failed["result"]["status"] == (
                "execution_claim_limit_exceeded"
            )

            assert failed["fencing_token"] == 5

            assert failed["version"] == session["version"] + 1

            assert failed["messages"] == original_messages

            assert failed["completed_steps"] == (
                session["completed_steps"]
            )

            stored = await repository.get_session(session_id)

            assert stored["status"] == "failed"

            assert stored["result"] == failed["result"]

            # Terminal sessions cannot be reclaimed.

            with pytest.raises(SessionConflictError):

                await repository.claim_execution(
                    session_id=session_id,
                    expected_version=stored["version"]
                )

        finally:

            await pool.execute(
                "DELETE FROM sessions WHERE session_id = $1",
                session_id
            )

@pytest.mark.asyncio
async def test_tool_budget_failure_persistence():

    load_dotenv()

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        session = await repository.create_session(
            task="Tool budget persistence test",
            instructions="Use available tools",
            max_steps=5
        )

        session_id = session["session_id"]

        try:

            claimed = await repository.claim_execution(
                session_id=session_id,
                expected_version=session["version"]
            )

            result = {
                "status": "tool_budget_exceeded",
                "output": None,
                "steps": 1,
                "reason": "response_tool_limit"
            }

            checkpoint = await repository.save_checkpoint(
                session_id=session_id,
                expected_version=claimed["version"],
                messages=claimed["messages"],
                completed_steps=1,
                provider_name="simulated",
                result=result,
                fencing_token=claimed["fencing_token"]
            )

            assert checkpoint["status"] == "failed"

            assert checkpoint["result"] == result

            assert checkpoint["completed_steps"] == 1

            assert checkpoint["version"] == claimed["version"] + 1

            stored = await repository.get_session(session_id)

            assert stored["status"] == "failed"

            assert stored["result"] == result

        finally:

            await pool.execute(
                "DELETE FROM sessions WHERE session_id = $1",
                session_id
            )