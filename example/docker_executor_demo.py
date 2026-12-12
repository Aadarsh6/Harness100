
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

        # Calculate captured output size

        captured_bytes = (
            len(result.stdout.encode("utf-8"))
            + len(result.stderr.encode("utf-8"))
        )

        # Prepare readable terminal output

        data = asdict(result)

        for stream in ("stdout", "stderr"):

            if len(data[stream]) > 200:

                data[stream] = (
                    data[stream][:200]
                    + "... [display truncated]"
                )

        data["captured_output_bytes"] = captured_bytes

        data["elapsed_seconds"] = round(elapsed, 2)

        print(json.dumps(data, indent=4))

        # Verify execution status

        assert result.status == expected_status

        if expected_status == "success":

            assert result.stdout.strip() == "5050"
            assert result.exit_code == 0

        elif expected_status == "failed":

            assert result.exit_code == 1
            assert "ZeroDivisionError" in result.stderr

        elif expected_status == "timeout":

            assert result.exit_code is None

        elif expected_status == "output_limit":

            assert captured_bytes == executor.MAX_OUTPUT_BYTES
            assert result.exit_code is None

        print(f"[PASS] {title}")

    print("\n[TEST] All 5 Docker executor experiments passed")


if __name__ == "__main__":

    asyncio.run(main())
