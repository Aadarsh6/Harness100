
import asyncio
import json

from uuid import uuid4

from persistence.database import database_pool

from persistence.session_repository import (
    SessionRepository,
    SessionConflictError
)


async def expect_conflict(operation):

    try:

        await operation

    except SessionConflictError:

        return

    raise AssertionError(
        "Expected SessionConflictError"
    )


async def main():

    async with database_pool(
        min_size=2,
        max_size=5
    ) as pool:

        repository = SessionRepository(pool)

        session_ids = []

        try:

            session = await repository.create_session(
                task="Concurrent session test",
                instructions="Use available tools"
            )

            session_id = session["session_id"]

            session_ids.append(session_id)

            # 1. Two independent workers read the same state

            worker_a = SessionRepository(pool)
            worker_b = SessionRepository(pool)

            state_a, state_b = await asyncio.gather(
                worker_a.get_session(session_id),
                worker_b.get_session(session_id)
            )

            assert state_a["version"] == 0
            assert state_b["version"] == 0

            print("[PASS] Both workers read version 0")

            # 2. Both attempt to start the same session

            results = await asyncio.gather(
                worker_a.start_session(
                    session_id,
                    state_a["version"]
                ),

                worker_b.start_session(
                    session_id,
                    state_b["version"]
                ),

                return_exceptions=True
            )

            successes = [
                result
                for result in results
                if isinstance(result, dict)
            ]

            conflicts = [
                result
                for result in results
                if isinstance(
                    result,
                    SessionConflictError
                )
            ]

            assert len(successes) == 1
            assert len(conflicts) == 1

            print("[PASS] Exactly one worker started session")
            print("[PASS] Conflicting update rejected")

            current = await repository.get_session(
                session_id
            )

            assert current["status"] == "running"
            assert current["version"] == 1

            print("[PASS] Session version incremented")

            # 3. Reject stale version even for a valid transition

            await expect_conflict(
                repository.cancel_session(
                    session_id,
                    expected_version=0
                )
            )

            assert await repository.get_session(
                session_id
            ) == current

            print("[PASS] Stale version rejected")

            # 4. Valid cancellation

            cancelled = await repository.cancel_session(
                session_id,
                expected_version=1
            )

            assert cancelled["status"] == "cancelled"
            assert cancelled["version"] == 2

            print("[PASS] Running session cancelled")

            # 5. Invalid transition with correct version

            await expect_conflict(
                repository.start_session(
                    session_id,
                    expected_version=2
                )
            )

            print("[PASS] Invalid state transition rejected")

            # 6. Verify failed update changed nothing

            restored = await repository.get_session(
                session_id
            )

            assert restored == cancelled

            print("[PASS] Rejected update preserved state")

            # 7. Cancel a queued session

            queued = await repository.create_session(
                task="Queued cancellation test",
                instructions="Test instructions"
            )

            session_ids.append(
                queued["session_id"]
            )

            queued_cancelled = (
                await repository.cancel_session(
                    queued["session_id"],
                    expected_version=0
                )
            )

            assert queued_cancelled["status"] == "cancelled"
            assert queued_cancelled["version"] == 1

            print("[PASS] Queued session cancelled")

            # 8. Unknown session

            await expect_conflict(
                repository.start_session(
                    uuid4(),
                    expected_version=0
                )
            )

            print("[PASS] Unknown session update rejected")

            # 9. Final database state

            print("\n--- Final Session State ---")

            print(json.dumps(
                restored,
                indent=4,
                default=str
            ))

        finally:

            for session_id in session_ids:

                await pool.execute(
                    """
                    DELETE FROM sessions
                    WHERE session_id = $1
                    """,
                    session_id
                )

    print("[PASS] Demonstration records cleaned up")

    print("\n[TEST] Session concurrency passed")


if __name__ == "__main__":

    asyncio.run(main())
