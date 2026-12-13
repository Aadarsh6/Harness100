
import asyncio
import json

from uuid import uuid4

from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue


async def main():

    async with redis_client() as client:

        stream = f"harness100:demo:jobs:{uuid4().hex}"

        queue = RedisJobQueue(
            client=client,
            stream=stream
        )

        try:

            # 1. Idempotent initialization

            await asyncio.gather(
                queue.initialize(),
                queue.initialize()
            )

            print("[PASS] Idempotent queue initialization")

            # 2. Empty queue

            jobs = await queue.receive(
                "worker-a",
                block_ms=0
            )

            assert jobs == []

            print("[PASS] Empty queue handled")

            # 3. Publish three logical sessions

            session_ids = [
                uuid4() for _ in range(3)
            ]

            message_ids = []

            for session_id in session_ids:

                message_id = await queue.publish(
                    session_id
                )

                message_ids.append(message_id)

            print("[PASS] Three jobs published")

            # 4. Worker A receives first job

            jobs = await queue.receive("worker-a")

            assert len(jobs) == 1

            original = jobs[0]

            assert original.session_id == session_ids[0]
            assert original.message_id == message_ids[0]

            print("[PASS] Job decoded correctly")

            # Worker A leaves job unacknowledged

            # 5. Worker B handles remaining jobs

            jobs = await queue.receive(
                "worker-b",
                count=2
            )

            assert len(jobs) == 2

            assert [
                job.session_id for job in jobs
            ] == session_ids[1:]

            for job in jobs:

                assert await queue.acknowledge(
                    job.message_id
                )

            print("[PASS] New jobs acknowledged")

            state = await queue.snapshot()

            assert state["pending_jobs"] == 1

            # 6. Reclaim abandoned job

            async def wait_for_reclaim():

                cursor = "0-0"

                while True:

                    batch = await queue.reclaim(
                        consumer="worker-b",
                        min_idle_ms=2000,
                        cursor=cursor,
                        count=10
                    )

                    assert not batch.deleted_ids

                    if batch.jobs:
                        return batch.jobs

                    cursor = batch.next_cursor

                    if cursor == "0-0":
                        await asyncio.sleep(0.1)

            recovered = await asyncio.wait_for(
                wait_for_reclaim(),
                timeout=10
            )

            assert recovered == [original]

            print("[PASS] Original job reclaimed")

            # 7. Acknowledge recovered job

            assert await queue.acknowledge(
                original.message_id
            )

            # Repeated acknowledgment changes nothing

            assert not await queue.acknowledge(
                original.message_id
            )

            print("[PASS] Repeated acknowledgment handled")

            # 8. Verify final queue state

            state = await queue.snapshot()

            assert state["pending_jobs"] == 0
            assert state["stream_length"] == 3

            assert await queue.receive(
                "worker-b",
                block_ms=0
            ) == []

            print("[PASS] No unfinished jobs")

            print("\n--- Final Queue Metrics ---")

            print(json.dumps(
                state,
                indent=4
            ))

        finally:

            await client.delete(stream)

    print("[PASS] Demonstration stream cleaned up")

    print("\n[TEST] Redis job queue passed")


if __name__ == "__main__":

    asyncio.run(main())
