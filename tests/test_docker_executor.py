
import sys

import pytest

from sandbox.docker_executor import (
    AsyncDockerExecutor,
    OutputLimitExceeded
)


@pytest.mark.asyncio
async def test_normal_output():

    executor = AsyncDockerExecutor()

    code, stdout, stderr = await executor._run_command(
        sys.executable,
        "-u",
        "-c",
        "print('Hello')"
    )

    assert code == 0
    assert stdout.strip() == "Hello"
    assert stderr == ""


@pytest.mark.asyncio
async def test_exact_output_limit():

    executor = AsyncDockerExecutor()

    executor.MAX_OUTPUT_BYTES = 4096

    code, stdout, stderr = await executor._run_command(
        sys.executable,
        "-u",
        "-c",
        "import sys; sys.stdout.write('x' * 4096)"
    )

    assert code == 0
    assert len(stdout) == 4096


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "program",
    [
        "print('x' * 100000)",

        "import sys; sys.stderr.write('x' * 100000)",

        (
            "import sys; "
            "sys.stdout.write('x' * 3000); "
            "sys.stderr.write('y' * 3000)"
        )
    ]
)
async def test_output_limit(program):

    executor = AsyncDockerExecutor()

    executor.MAX_OUTPUT_BYTES = 4096

    with pytest.raises(OutputLimitExceeded) as caught:

        await executor._run_command(
            sys.executable,
            "-u",
            "-c",
            program
        )

    captured = (
        len(caught.value.stdout.encode("utf-8"))
        + len(caught.value.stderr.encode("utf-8"))
    )

    assert captured == 4096
