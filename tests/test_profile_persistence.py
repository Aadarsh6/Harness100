
import os

import pytest

from dotenv import load_dotenv

from persistence.database import database_pool
from persistence.session_repository import SessionRepository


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
