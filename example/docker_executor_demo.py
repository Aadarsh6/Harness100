
import asyncio
import json
import time

from dataclasses import asdict

from sandbox.docker_executor import AsyncDockerExecutor


async def main():

    executor = AsyncDockerExecutor()

    experiments = [
    (
        "Successful execution",
        "print(sum(range(101)))",
        "success"
    ),
    (
        "Runtime error",
        "print(10 / 0)",
        "failed"
    ),
    (
        "Execution timeout",
        "while True: pass",
        "timeout"
    ),
    (
        "Excessive stdout",
        "print('x' * 100000)",
        "output_limit"
    ),
    (
        "Excessive stderr",
        "import sys; sys.stderr.write('x' * 100000)",
        "output_limit"
    )
]

    for title, code, expected_status in experiments:

        print(f"\n--- {title} ---")

        start = time.perf_counter()

        result = await executor.execute(
            code,
            timeout=5
        )

        elapsed = time.perf_counter() - start

        print(json.dumps(
            asdict(result),
            indent=4
        ))

        print(f"Elapsed: {elapsed:.2f}s")

        assert result.status == expected_status

        if expected_status == "success":

            assert result.stdout.strip() == "5050"

    print("\n[TEST] Docker executor passed")


if __name__ == "__main__":

    asyncio.run(main())
