
import asyncio
import json

from uuid import uuid4

from coordination.redis_client import redis_client
from coordination.lease import RedisLeaseManager


async def main():

    async with redis_client() as client:

        manager = RedisLeaseManager(
            client,
            prefix=f"harness100:demo:lease:{uuid4().hex}"
        )

        session_id = uuid4()

        try:

            # 1. Concurrent acquisition

            first, second = await asyncio.gather(
                manager.acquire(
                    session_id,
                    "worker-a",
                    ttl_ms=5000
                ),
                manager.acquire(
                    session_id,
                    "worker-b",
                    ttl_ms=5000
                )
            )

            leases = [
                lease
                for lease in (first, second)
                if lease is not None
            ]

            assert len(leases) == 1

            owner = leases[0]

            print("[PASS] Exactly one worker acquired lease")

            print("Initial owner:", owner.worker_id)

            assert await manager.is_owner(owner)

            # 2. Verify lease renewal

            await asyncio.sleep(0.5)

            before = await manager.remaining_ms(
                session_id
            )

            assert await manager.renew(owner)

            after = await manager.remaining_ms(
                session_id
            )

            assert after > before

            print("[PASS] Lease renewed")

            print(f"TTL before renewal: {before}ms")
            print(f"TTL after renewal: {after}ms")

            # 3. Simulate worker disappearing

            print("\n[FAULT] Worker stopped renewing")

            async def wait_for_expiration():

                while await client.exists(
                    manager.key(session_id)
                ):

                    await asyncio.sleep(0.1)

            await asyncio.wait_for(
                wait_for_expiration(),
                timeout=10
            )

            assert not await manager.is_owner(owner)

            print("[PASS] Original lease expired")

            # 4. Another worker acquires ownership

            replacement_worker = (
                "worker-b"
                if owner.worker_id == "worker-a"
                else "worker-a"
            )

            replacement = await manager.acquire(
                session_id,
                replacement_worker,
                ttl_ms=5000
            )

            assert replacement is not None

            print("[PASS] Replacement worker acquired lease")

            # 5. Stale worker cannot renew or release

            assert not await manager.renew(owner)

            print("[PASS] Stale lease renewal rejected")

            assert not await manager.release(owner)

            print("[PASS] Stale lease release rejected")

            assert await manager.is_owner(
                replacement
            )

            print("[PASS] Replacement ownership preserved")

            # 6. Valid release

            assert await manager.release(
                replacement
            )

            assert not await manager.is_owner(
                replacement
            )

            print("[PASS] Current owner released lease")

            # 7. Same worker acquires a new lease

            new_lease = await manager.acquire(
                session_id,
                replacement_worker,
                ttl_ms=5000
            )

            assert new_lease is not None

            assert (
                new_lease.token != replacement.token
            )

            assert not await manager.renew(
                replacement
            )

            assert not await manager.release(
                replacement
            )

            assert await manager.is_owner(new_lease)

            print("[PASS] Same-worker stale token rejected")

            print("\n--- Lease Summary ---")

            print(json.dumps({
                "initial_owner": owner.worker_id,
                "replacement_owner": replacement.worker_id,
                "current_owner": new_lease.worker_id,
                "unique_acquisition_tokens": True,
                "stale_renewal_rejected": True,
                "stale_release_rejected": True
            }, indent=4))

            assert await manager.release(new_lease)

            assert not await client.exists(
                manager.key(session_id)
            )

            print("[PASS] Final lease released")

        finally:

            # Only remove this experiment's unique key

            await client.delete(
                manager.key(session_id)
            )

    print("\n[TEST] Redis lease management passed")


if __name__ == "__main__":

    asyncio.run(main())
