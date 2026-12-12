
import asyncio
import json

from uuid import uuid4

from persistence.database import database_pool
from persistence.session_repository import SessionRepository


async def main():

    # 1. Create persistent session

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        session = await repository.create_session(
            task="Calculate the sum from 0 to 100",
            instructions="Use available tools",
            max_steps=5
        )

        session_id = session["session_id"]

        print("\n--- Created Session ---")

        print(json.dumps(
            session,
            indent=4,
            default=str
        ))

        assert session["status"] == "queued"
        assert session["completed_steps"] == 0
        assert session["max_steps"] == 5
        assert session["version"] == 0
        assert session["provider_name"] is None
        assert session["result"] is None

        assert session["messages"] == [
            {
                "role": "system",
                "content": "Use available tools"
            },
            {
                "role": "user",
                "content": "Calculate the sum from 0 to 100"
            }
        ]

        print("[PASS] Session creation")

    # Original database pool is now closed

    print("[PASS] Original database pool closed")

    # 2. Reconnect using a completely new pool

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        try:

            restored = await repository.get_session(
                session_id
            )

            assert restored == session

            print("[PASS] Persistent session retrieved")

            assert isinstance(
                restored["messages"],
                list
            )

            print("[PASS] JSONB deserialization")

            # 3. Unknown session

            missing = await repository.get_session(
                uuid4()
            )

            assert missing is None

            print("[PASS] Unknown session handling")

            # 4. Invalid execution budget

            try:

                await repository.create_session(
                    task="Invalid task",
                    instructions="Test",
                    max_steps=0
                )

            except ValueError:

                print("[PASS] Invalid budget rejected")

            else:

                raise AssertionError(
                    "Invalid budget accepted"
                )

        finally:

            # Remove only this demonstration record

            await pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )

    print("[PASS] Demonstration record cleaned up")

    print("\n[TEST] Session repository passed")


if __name__ == "__main__":

    asyncio.run(main())

