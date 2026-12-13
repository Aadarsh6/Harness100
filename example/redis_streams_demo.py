
import asyncio
import json

from uuid import uuid4

from coordination.redis_client import redis_client


async def main():

    async with redis_client() as client:

        stream = f"harness100:demo:jobs:{uuid4().hex}"

        group = "harness-workers"

        try:

            # 1. Create consumer group

            await client.xgroup_create(
                name=stream,
                groupname=group,
                id="0-0",
                mkstream=True
            )

            print("[PASS] Consumer group created")

            # 2. Publish three jobs

            job_ids = []

            for number in range(1, 4):

                message_id = await client.xadd(
                    stream,
                    {
                        "session_id": str(uuid4()),
                        "task": f"Task {number}"
                    }
                )

                job_ids.append(message_id)

            assert await client.xlen(stream) == 3

            print("[PASS] Three jobs published")

            # 3. Worker A receives first job

            response = await client.xreadgroup(
                groupname=group,
                consumername="worker-a",
                streams={stream: ">"},
                count=1
            )

            message_id, payload = response[0][1][0]

            assert message_id == job_ids[0]

            print(
                "Worker A received:",
                payload
            )

            pending = await client.xpending(
                stream,
                group
            )

            assert pending["pending"] == 1

            print("[PASS] Delivered job tracked in PEL")

            # 4. Simulate Worker A disappearing

            print(
                "\n[FAULT] Worker A stopped "
                "without acknowledgment"
            )

            # 5. Worker B processes remaining new jobs

            response = await client.xreadgroup(
                groupname=group,
                consumername="worker-b",
                streams={stream: ">"},
                count=2
            )

            received_jobs = response[0][1]

            assert len(received_jobs) == 2

            assert [
                item[0]
                for item in received_jobs
            ] == job_ids[1:]

            for received_id, fields in received_jobs:

                print(
                    "Worker B processed:",
                    fields
                )

                acknowledged = await client.xack(
                    stream,
                    group,
                    received_id
                )

                assert acknowledged == 1

            print("[PASS] Remaining jobs acknowledged")

            # 6. Original unfinished job still exists

            pending = await client.xpending(
                stream,
                group
            )

            assert pending["pending"] == 1

            print("[PASS] Unfinished job preserved")

            print("\n--- Pending Entries ---")

            entries = await client.xpending_range(
                stream,
                group,
                min="-",
                max="+",
                count=10
            )

            print(json.dumps(
                entries,
                indent=4
            ))

            assert entries[0]["consumer"] == "worker-a"

            # 7. Reclaim unfinished job after idle threshold

            async def reclaim():

                cursor = "0-0"

                while True:

                    response = await client.xautoclaim(
                        name=stream,
                        groupname=group,
                        consumername="worker-b",
                        min_idle_time=2000,
                        start_id=cursor,
                        count=10
                    )

                    cursor, messages, deleted = response

                    assert not deleted

                    if messages:

                        return messages

                    if cursor == "0-0":

                        await asyncio.sleep(0.1)

            reclaimed = await asyncio.wait_for(
                reclaim(),
                timeout=10
            )

            assert len(reclaimed) == 1

            recovered_id, recovered_payload = reclaimed[0]

            assert recovered_id == message_id

            assert recovered_payload == payload

            print("\n[PASS] Unfinished job reclaimed")

            # 8. Verify new consumer ownership

            entries = await client.xpending_range(
                stream,
                group,
                min="-",
                max="+",
                count=10
            )

            assert entries[0]["consumer"] == "worker-b"

            assert entries[0]["times_delivered"] == 2

            print("[PASS] Consumer ownership transferred")

            print("[PASS] Duplicate delivery observed")

            # 9. Finish reclaimed job

            acknowledged = await client.xack(
                stream,
                group,
                recovered_id
            )

            assert acknowledged == 1

            pending = await client.xpending(
                stream,
                group
            )

            assert pending["pending"] == 0

            print("[PASS] Recovered job acknowledged")

            # 10. Acknowledgment does not delete stream data

            assert await client.xlen(stream) == 3

            print("[PASS] Stream history preserved")

            print("\n--- Final Stream Metrics ---")

            print(json.dumps({
                "published_jobs": 3,
                "acknowledged_jobs": 3,
                "reclaimed_jobs": 1,
                "pending_jobs": pending["pending"],
                "stream_length": await client.xlen(stream)
            }, indent=4))

        finally:

            await client.delete(stream)

        assert not await client.exists(stream)

        print("[PASS] Demonstration stream cleaned up")

    print("\n[TEST] Redis Streams passed")


if __name__ == "__main__":

    asyncio.run(main())
