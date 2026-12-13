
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

    raise AssertionError("Expected fencing conflict")


async def main():

    async with database_pool(
        min_size=2,
        max_size=5
    ) as pool:

        repository = SessionRepository(pool)

        session = await repository.create_session(
            task="Calculate sum",
            instructions="Use available tools",
            max_steps=5
        )

        session_id = session["session_id"]

        try:

            assert session["fencing_token"] == 0

            # 1. Competing execution claims

            claims = await asyncio.gather(
                repository.claim_execution(
                    session_id,
                    expected_version=0
                ),
                repository.claim_execution(
                    session_id,
                    expected_version=0
                ),
                return_exceptions=True
            )

            winners = [
                item for item in claims
                if isinstance(item, dict)
            ]

            conflicts = [
                item for item in claims
                if isinstance(
                    item,
                    SessionConflictError
                )
            ]

            assert len(winners) == 1
            assert len(conflicts) == 1

            worker_a = winners[0]

            assert worker_a["fencing_token"] == 1
            assert worker_a["version"] == 1

            print("[PASS] Exactly one execution claim succeeded")
            print("Worker A fencing token:", worker_a["fencing_token"])

            # 2. Worker A commits progress

            messages = worker_a["messages"] + [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "calculate_sum",
                                "arguments": '{"number": 100}'
                            }
                        }
                    ]
                },
                {
                    "role": "tool",
                    "tool_call_id": "call_1",
                    "content": '{"sum": 5050}'
                }
            ]

            checkpoint = await repository.save_checkpoint(
                session_id=session_id,
                expected_version=worker_a["version"],
                messages=messages,
                completed_steps=1,
                provider_name="simulated",
                fencing_token=worker_a["fencing_token"]
            )

            assert checkpoint["version"] == 2
            assert checkpoint["fencing_token"] == 1

            print("[PASS] Current owner committed checkpoint")

            # 3. Simulate ownership replacement

            print("\n[FAULT] Simulating ownership replacement")

            worker_b = await repository.claim_execution(
                session_id,
                expected_version=checkpoint["version"]
            )

            assert worker_b["fencing_token"] == 2
            assert worker_b["version"] == 3
            assert worker_b["completed_steps"] == 1
            assert worker_b["messages"] == messages

            print("[PASS] Replacement ownership established")
            print("Worker B fencing token:", worker_b["fencing_token"])
            print("[PASS] Committed progress preserved")

            # 4. Prepare final checkpoint

            final_result = {
                "status": "verified",
                "output": '{"sum": 5050}',
                "steps": 2
            }

            final_messages = messages + [
                {
                    "role": "assistant",
                    "content": final_result["output"]
                }
            ]

            # 5. Stale worker knows latest version
            # but still holds the old fencing token

            await expect_conflict(
                repository.save_checkpoint(
                    session_id=session_id,
                    expected_version=worker_b["version"],
                    messages=final_messages,
                    completed_steps=2,
                    provider_name="simulated",
                    result=final_result,
                    fencing_token=worker_a["fencing_token"]
                )
            )

            print("[PASS] Stale fencing token rejected")
            print("[PASS] Correct version cannot bypass fencing")

            # 6. Stale worker attempts failure update

            await expect_conflict(
                repository.fail_provider(
                    session_id=session_id,
                    expected_version=worker_b["version"],
                    completed_steps=1,
                    error_code="http_503",
                    fencing_token=worker_a["fencing_token"]
                )
            )

            print("[PASS] Stale provider failure rejected")

            # 7. Legacy execution cannot bypass fencing

            await expect_conflict(
                repository.reclaim_interrupted_session(
                    session_id,
                    expected_version=worker_b["version"]
                )
            )

            await expect_conflict(
                repository.save_checkpoint(
                    session_id=session_id,
                    expected_version=worker_b["version"],
                    messages=final_messages,
                    completed_steps=2,
                    provider_name="simulated",
                    result=final_result
                )
            )

            print("[PASS] Legacy execution bypass rejected")

            assert await repository.get_session(
                session_id
            ) == worker_b

            print("[PASS] Rejected writes preserved state")

            # 8. Current owner completes session

            completed = await repository.save_checkpoint(
                session_id=session_id,
                expected_version=worker_b["version"],
                messages=final_messages,
                completed_steps=2,
                provider_name="simulated",
                result=final_result,
                fencing_token=worker_b["fencing_token"]
            )

            assert completed["status"] == "completed"
            assert completed["version"] == 4
            assert completed["fencing_token"] == 2
            assert completed["result"] == final_result

            print("[PASS] Current owner completed session")

            # 9. Terminal sessions cannot be claimed

            await expect_conflict(
                repository.claim_execution(
                    session_id,
                    expected_version=completed["version"]
                )
            )

            print("[PASS] Completed session protected")

            print("\n--- Fencing Summary ---")

            print(json.dumps({
                "original_fencing_token": 1,
                "replacement_fencing_token": 2,
                "final_fencing_token": completed["fencing_token"],
                "final_version": completed["version"],
                "completed_steps": completed["completed_steps"],
                "status": completed["status"],
                "result": completed["result"]
            }, indent=4))

        finally:

            await pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )

    print("[PASS] Demonstration record cleaned up")

    print("\n[TEST] Database fencing passed")


if __name__ == "__main__":

    asyncio.run(main())
