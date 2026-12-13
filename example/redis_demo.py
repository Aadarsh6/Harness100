
import asyncio
import json
import time

from uuid import uuid4

from coordination.redis_client import redis_client


async def main():

    async with redis_client() as client:

        assert await client.ping()

        print("[PASS] Redis connectivity")

        prefix = f"harness100:demo:{uuid4().hex}"

        key = f"{prefix}:value"

        lease_key = f"{prefix}:owner"

        try:

            # 1. Basic key-value storage

            await client.set(key, "Harness100")

            assert await client.get(key) == "Harness100"

            print("[PASS] Key-value storage")

            # 2. Atomic conditional acquisition

            first = await client.set(
                lease_key,
                "worker-a",
                nx=True,
                ex=5
            )

            assert first is True

            print("[PASS] Worker A acquired key")

            second = await client.set(
                lease_key,
                "worker-b",
                nx=True,
                ex=5
            )

            assert not second

            assert (
                await client.get(lease_key)
                == "worker-a"
            )

            print("[PASS] Worker B acquisition rejected")

            # 3. Verify expiration

            ttl = await client.ttl(lease_key)

            assert 0 <= ttl <= 5

            print("Remaining TTL:", ttl)

            start = time.perf_counter()

            async def wait_for_expiration():

                while await client.exists(lease_key):

                    await asyncio.sleep(0.1)

            await asyncio.wait_for(
                wait_for_expiration(),
                timeout=10
            )

            elapsed = time.perf_counter() - start

            print(
                f"[PASS] Key expired after "
                f"{elapsed:.2f}s of observation"
            )

            # 4. Another worker can acquire expired key

            acquired = await client.set(
                lease_key,
                "worker-b",
                nx=True,
                ex=5
            )

            assert acquired is True

            assert (
                await client.get(lease_key)
                == "worker-b"
            )

            print("[PASS] Worker B acquired expired key")

            # 5. Inspect Redis server configuration

            info = await client.info("server")

            persistence = await client.info(
                "persistence"
            )

            metrics = {
                "redis_version": info["redis_version"],
                "aof_enabled": persistence["aof_enabled"],
                "current_owner": await client.get(
                    lease_key
                ),
                "remaining_ttl": await client.ttl(
                    lease_key
                )
            }

            assert metrics["aof_enabled"] == 1

            print("\n--- Redis Infrastructure ---")

            print(json.dumps(metrics, indent=4))

        finally:

            await client.delete(key, lease_key)

        assert not await client.exists(
            key,
            lease_key
        )

        print("[PASS] Demonstration keys cleaned up")

    print("[PASS] Redis client closed")

    print("\n[TEST] Redis infrastructure passed")


if __name__ == "__main__":

    asyncio.run(main())
