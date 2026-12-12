
import asyncio
import json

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

    raise AssertionError("Expected checkpoint conflict")


async def main():

    async with database_pool(
        min_size=2,
        max_size=5
    ) as pool:

        repository = SessionRepository(pool)

        session = await repository.create_session(
            task="Calculate the sum from 0 to 100",
            instructions="Use available tools",
            max_steps=2
        )

        session_id = session["session_id"]

        try:

            # 1. Start session

            running = await repository.start_session(
                session_id,
                expected_version=0
            )

            assert running["version"] == 1
            assert running["status"] == "running"

            print("[PASS] Session started")

            # 2. Simulate completed tool execution

            messages = running["messages"] + [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "calculate_sum",
                                "arguments": json.dumps({
                                    "number": 100
                                })
                            }
                        }
                    ],
                    "extra_content": {
                        "google": {
                            "thought_signature": (
                                "synthetic-test-metadata"
                            )
                        }
                    }
                },
                {
                    "role": "tool",
                    "tool_call_id": "call_1",
                    "content": json.dumps({
                        "status": "success",
                        "stdout": "5050\n",
                        "exit_code": 0
                    })
                }
            ]

            # 3. Reject skipped checkpoint

            await expect_conflict(
                repository.save_checkpoint(
                    session_id=session_id,
                    expected_version=1,
                    messages=messages,
                    completed_steps=2,
                    provider_name="gemini"
                )
            )

            print("[PASS] Skipped step rejected")

            # 4. Commit first checkpoint

            checkpoint = await repository.save_checkpoint(
                session_id=session_id,
                expected_version=1,
                messages=messages,
                completed_steps=1,
                provider_name="gemini"
            )

            assert checkpoint["version"] == 2
            assert checkpoint["completed_steps"] == 1
            assert checkpoint["status"] == "running"
            assert checkpoint["provider_name"] == "gemini"
            assert checkpoint["messages"] == messages

            print("[PASS] First checkpoint committed")

            # 5. Retrieve persisted checkpoint

            restored = await repository.get_session(
                session_id
            )

            assert restored == checkpoint

            assert (
                restored["messages"][2]
                ["extra_content"]["google"]
                ["thought_signature"]
                == "synthetic-test-metadata"
            )

            print("[PASS] Checkpoint restored")
            print("[PASS] Provider metadata preserved")

            # 6. Reject stale checkpoint

            await expect_conflict(
                repository.save_checkpoint(
                    session_id=session_id,
                    expected_version=1,
                    messages=messages,
                    completed_steps=2,
                    provider_name="gemini"
                )
            )

            print("[PASS] Stale checkpoint rejected")

            # 7. Reject provider switching

            await expect_conflict(
                repository.save_checkpoint(
                    session_id=session_id,
                    expected_version=2,
                    messages=messages,
                    completed_steps=2,
                    provider_name="groq"
                )
            )

            print("[PASS] Provider mismatch rejected")

            assert await repository.get_session(
                session_id
            ) == checkpoint

            print("[PASS] Rejected writes preserved state")

            # 8. Prepare final response

            output = json.dumps({
                "sum": 5050
            })

            final_messages = messages + [
                {
                    "role": "assistant",
                    "content": output
                }
            ]

            final_result = {
                "status": "verified",
                "output": output,
                "steps": 2
            }

            # 9. Two competing final checkpoint writes

            async def finish():

                return await repository.save_checkpoint(
                    session_id=session_id,
                    expected_version=2,
                    messages=final_messages,
                    completed_steps=2,
                    provider_name="gemini",
                    result=final_result
                )

            results = await asyncio.gather(
                finish(),
                finish(),
                return_exceptions=True
            )

            successes = [
                item for item in results
                if isinstance(item, dict)
            ]

            conflicts = [
                item for item in results
                if isinstance(item, SessionConflictError)
            ]

            assert len(successes) == 1
            assert len(conflicts) == 1

            completed = successes[0]

            print("[PASS] Concurrent checkpoint conflict handled")

            # 10. Verify atomic final state

            assert completed["status"] == "completed"
            assert completed["completed_steps"] == 2
            assert completed["version"] == 3
            assert completed["result"] == final_result
            assert completed["messages"] == final_messages

            print("[PASS] Final result committed atomically")

            # 11. Reject modification after completion

            await expect_conflict(
                repository.save_checkpoint(
                    session_id=session_id,
                    expected_version=3,
                    messages=final_messages,
                    completed_steps=3,
                    provider_name="gemini"
                )
            )

            assert await repository.get_session(
                session_id
            ) == completed

            print("[PASS] Completed session protected")

            print("\n--- Final Persistent Session ---")

            print(json.dumps(
                completed,
                indent=4,
                default=str
            ))

        finally:

            await pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )

    print("[PASS] Demonstration record cleaned up")

    print("\n[TEST] Transactional checkpointing passed")


if __name__ == "__main__":

    asyncio.run(main())
