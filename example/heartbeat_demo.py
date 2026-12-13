
import asyncio
import time
import json

from uuid import uuid4

from coordination.redis_client import redis_client
from coordination.lease import RedisLeaseManager

from coordination.heartbeat import (
    run_with_lease,
    LeaseLostError
)


async def main():

    async with redis_client() as client:

        manager = RedisLeaseManager(
            client,
            prefix=f"harness100:demo:heartbeat:{uuid4().hex}"
        )

        session_id = uuid4()

        supervisor = None

        try:

            # 1. Acquire initial lease

            owner = await manager.acquire(
                session_id,
                "worker-a",
                ttl_ms=3000
            )

            assert owner is not None

            print("[PASS] Initial lease acquired")

            # 2. Execute longer than original TTL

            async def healthy_operation():

                await asyncio.sleep(3.5)

                assert await manager.is_owner(owner)

                competitor = await manager.acquire(
                    session_id,
                    "worker-b",
                    ttl_ms=3000
                )

                assert competitor is None

                return 5050

            start = time.perf_counter()

            result = await run_with_lease(
                manager,
                owner,
                healthy_operation,
                interval_seconds=0.5,
                renew_timeout=0.75
            )

            elapsed = time.perf_counter() - start

            assert result == 5050
            assert elapsed > 3
            assert await manager.is_owner(owner)

            print("[PASS] Execution exceeded original TTL")
            print("[PASS] Automatic renewal maintained ownership")
            print("[PASS] Competing worker rejected")

            print(f"Execution duration: {elapsed:.2f}s")

            assert await manager.release(owner)

            # 3. Start another supervised operation

            owner = await manager.acquire(
                session_id,
                "worker-a",
                ttl_ms=3000
            )

            assert owner is not None

            started = asyncio.Event()
            cancelled = asyncio.Event()

            async def interrupted_operation():

                started.set()

                try:

                    await asyncio.sleep(60)

                except asyncio.CancelledError:

                    cancelled.set()

                    print("[PASS] Running operation cancelled")

                    raise

            supervisor = asyncio.create_task(
                run_with_lease(
                    manager,
                    owner,
                    interrupted_operation,
                    interval_seconds=0.5,
                    renew_timeout=0.75
                )
            )

            await asyncio.wait_for(
                started.wait(),
                timeout=5
            )

            print("\n[FAULT] Revoking active worker lease")

            # Deliberately revoke the current lease

            assert await manager.release(owner)

            # Replacement worker acquires ownership

            replacement = await manager.acquire(
                session_id,
                "worker-b",
                ttl_ms=5000
            )

            assert replacement is not None

            start = time.perf_counter()

            # 4. Verify heartbeat detects lost ownership

            try:

                await asyncio.wait_for(
                    supervisor,
                    timeout=5
                )

            except LeaseLostError:

                print("[PASS] Heartbeat detected ownership loss")

            else:

                raise AssertionError(
                    "Expected LeaseLostError"
                )

            detection_time = (
                time.perf_counter() - start
            )

            assert cancelled.is_set()

            assert supervisor.done()

            assert await manager.is_owner(replacement)

            assert not await manager.release(owner)

            print("[PASS] Replacement ownership preserved")

            print("[PASS] Stale worker cannot release replacement lease")

            # 5. Verify cleanup

            assert await manager.release(replacement)

            assert not await client.exists(
                manager.key(session_id)
            )

            print("[PASS] Final lease released")

            print("\n--- Heartbeat Summary ---")

            print(json.dumps({
                "original_ttl_ms": 3000,
                "healthy_execution_seconds": elapsed,
                "heartbeat_interval_ms": 500,
                "ownership_loss_detection_ms": (
                    detection_time * 1000
                ),
                "execution_cancelled": cancelled.is_set(),
                "replacement_ownership_preserved": True
            }, indent=4))

        finally:

            if supervisor is not None:

                if not supervisor.done():
                    supervisor.cancel()

                await asyncio.gather(
                    supervisor,
                    return_exceptions=True
                )

            await client.delete(
                manager.key(session_id)
            )

    print("\n[TEST] Automatic heartbeats passed")


if __name__ == "__main__":

    asyncio.run(main())
