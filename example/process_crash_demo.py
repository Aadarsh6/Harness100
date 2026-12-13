
import asyncio
import json
import sys
import time

from uuid import UUID

from gateway.async_gateway import AsyncLLMGateway
from gateway.async_failover import AsyncSessionFailoverProvider

from persistence.database import database_pool
from persistence.session_repository import SessionRepository

from runtime.persistent_harness import PersistentAsyncHarness

from sandbox.pool import AsyncSandboxPool

from example.sandbox_harness_demo import (
    SimulatedProvider,
    create_registry,
    verify
)

from example.session_recovery_demo import recovered_execution


CHECKPOINT_MARKER = "[READY_FOR_CRASH]"


class CrashTestProvider(SimulatedProvider):

    async def complete(self, messages, tools):

        if any(
            message["role"] == "tool"
            for message in messages
        ):

            print(CHECKPOINT_MARKER, flush=True)

            # Block until the parent kills this process

            await asyncio.Event().wait()

        return await super().complete(
            messages,
            tools
        )


async def worker(session_id):

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        gateway = AsyncLLMGateway(
            provider=CrashTestProvider(),
            max_concurrency=2
        )

        provider = AsyncSessionFailoverProvider({
            "simulated": gateway
        })

        harness = PersistentAsyncHarness(
            provider=provider,
            registry=create_registry(sandbox_pool),
            repository=repository
        )

        await harness.run_session(
            session_id=session_id,
            verifier=verify
        )


async def recovery_worker(session_id):

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        checkpoint = await repository.get_session(
            session_id
        )

        assert checkpoint is not None

    # Reuse our verified recovery implementation

    await recovered_execution(checkpoint)


async def launch_process(mode, session_id):

    return await asyncio.create_subprocess_exec(
        sys.executable,
        "-u",
        "-m",
        "example.process_crash_demo",
        mode,
        str(session_id),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT
    )


async def wait_for_checkpoint(process):

    while True:

        line = await process.stdout.readline()

        if not line:

            raise RuntimeError(
                "Worker exited before checkpoint"
            )

        text = line.decode(
            "utf-8",
            errors="replace"
        ).strip()

        print(text)

        if text == CHECKPOINT_MARKER:

            return


async def stop_process(process):

    if process is not None:

        if process.returncode is None:

            try:

                process.kill()

            except ProcessLookupError:

                pass

        await process.communicate()


async def main():

    start = time.perf_counter()

    original = None
    recovered = None

    async with database_pool() as pool:

        repository = SessionRepository(pool)

        session = await repository.create_session(
            task="Calculate sum from 0 to 100",
            instructions="Use calculate_sum tool",
            max_steps=5
        )

        session_id = session["session_id"]

        try:

            # 1. Launch independent worker process

            original = await launch_process(
                "worker",
                session_id
            )

            print("\nOriginal worker PID:", original.pid)

            # 2. Wait for first committed checkpoint

            await asyncio.wait_for(
                wait_for_checkpoint(original),
                timeout=60
            )

            checkpoint = await repository.get_session(
                session_id
            )

            assert checkpoint["status"] == "running"
            assert checkpoint["completed_steps"] == 1
            assert checkpoint["version"] == 2
            assert checkpoint["provider_name"] == "simulated"

            assert original.returncode is None

            print("[PASS] Durable checkpoint confirmed")

            # 3. Forcefully terminate worker

            print("\n[FAULT] Killing original worker")

            original.kill()

            await asyncio.wait_for(
                original.communicate(),
                timeout=10
            )

            assert original.returncode != 0

            print(
                "[PASS] Original worker terminated:",
                original.returncode
            )

            # 4. Verify checkpoint survived actual termination

            restored = await repository.get_session(
                session_id
            )

            assert restored == checkpoint

            print("[PASS] Checkpoint survived process crash")

            # 5. Launch completely new recovery process

            recovered = await launch_process(
                "recover",
                session_id
            )

            print("\nRecovery worker PID:", recovered.pid)

            stdout, _ = await asyncio.wait_for(
                recovered.communicate(),
                timeout=60
            )

            print(stdout.decode(
                "utf-8",
                errors="replace"
            ))

            assert recovered.returncode == 0

            # 6. Independently verify completed state

            completed = await repository.get_session(
                session_id
            )

            assert completed["status"] == "completed"
            assert completed["completed_steps"] == 2
            assert completed["version"] == 4
            assert completed["provider_name"] == "simulated"

            assert completed["result"]["status"] == "verified"

            assert json.loads(
                completed["result"]["output"]
            ) == {"sum": 5050}

            assert (
                completed["messages"][:-1]
                == checkpoint["messages"]
            )

            print("[PASS] Cross-process recovery verified")

            print("\n--- Crash Recovery Summary ---")

            print(json.dumps({
                "original_worker_pid": original.pid,
                "original_exit_code": original.returncode,
                "recovery_worker_pid": recovered.pid,
                "recovery_exit_code": recovered.returncode,
                "checkpoint_version": checkpoint["version"],
                "final_version": completed["version"],
                "completed_steps": completed["completed_steps"],
                "result": completed["result"]
            }, indent=4))

        finally:

            await stop_process(original)

            await stop_process(recovered)

            await pool.execute(
                """
                DELETE FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )

    elapsed = time.perf_counter() - start

    print("[PASS] Demonstration record cleaned up")

    print(f"\nTotal elapsed: {elapsed:.2f}s")

    print("\n[TEST] Actual process crash recovery passed")


if __name__ == "__main__":

    if len(sys.argv) == 1:

        asyncio.run(main())

    elif sys.argv[1] == "worker":

        asyncio.run(worker(UUID(sys.argv[2])))

    elif sys.argv[1] == "recover":

        asyncio.run(recovery_worker(UUID(sys.argv[2])))

    else:

        raise ValueError("Unknown execution mode")
