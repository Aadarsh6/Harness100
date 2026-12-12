
import asyncio
import uuid
import math

from dataclasses import dataclass


@dataclass
class ExecutionResult:

    status: str
    stdout: str
    stderr: str
    exit_code: int | None
    container_name: str

class OutputLimitExceeded(Exception):

    def __init__(self, stdout, stderr):

        super().__init__("Output limit exceeded")

        self.stdout = stdout
        self.stderr = stderr



class AsyncDockerExecutor:

    IMAGE = "python:3.13-slim"
    MAX_OUTPUT_BYTES = 64 * 1024
    CHUNK_SIZE = 4096


    async def _run_command(self, *args, timeout=15):

        process = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=self.CHUNK_SIZE
        )

        stdout_buffer = bytearray()
        stderr_buffer = bytearray()

        limit_exceeded = False

        def stop_process():

            if process.returncode is None:

                try:
                    process.kill()

                except ProcessLookupError:
                    pass

        async def read_stream(stream, buffer):

            nonlocal limit_exceeded

            while True:

                chunk = await stream.read( 
                    #!We read up to 4,096 bytes at a time.
                    self.CHUNK_SIZE
                )

                if not chunk:
                    break

                # Shared output budget

                remaining = (
                    self.MAX_OUTPUT_BYTES
                    - len(stdout_buffer)
                    - len(stderr_buffer)
                )

                buffer.extend(
                    chunk[:remaining]
                )

                if len(chunk) > remaining:

                    if not limit_exceeded:

                        limit_exceeded = True

                        stop_process()

        communication = asyncio.gather(
            read_stream(
                process.stdout,
                stdout_buffer
            ),
            read_stream(
                process.stderr,
                stderr_buffer
            ),
            process.wait()
        )

        try:

            await asyncio.wait_for(
                asyncio.shield(communication),
                timeout=timeout
            )

        except (TimeoutError, asyncio.CancelledError):

            stop_process()

            await communication

            raise

        stdout = stdout_buffer.decode(
            "utf-8",
            errors="replace"
        )

        stderr = stderr_buffer.decode(
            "utf-8",
            errors="replace"
        )

        if limit_exceeded:

            raise OutputLimitExceeded(
                stdout,
                stderr
            )

        return process.returncode, stdout, stderr

    async def _docker(self, *args, timeout=15):

        return await self._run_command(
            "docker",
            *args,
            timeout=timeout
        )


    async def execute(self, code, timeout=5):

        if not isinstance(code, str) or not code.strip():
            raise ValueError("Python code is required")

        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Invalid timeout")

        name = f"harness100-{uuid.uuid4().hex}" #!This prevents naming conflicts when multiple agents execute tools concurrently and lets us identify the exact container to remove.

        try:

            # 1. Create restricted container

            exit_code, stdout, stderr = await self._docker(
                "create",
                "--name", name,
                "--label", "managed-by=harness100",
                "--pull", "never",
                "--network", "none",
                "--memory", "128m",
                "--memory-swap", "128m",
                "--cpus", "0.5",
                "--pids-limit", "64",
                "--read-only",
                "--user", "1000:1000",
                "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges",
                "--log-driver", "local",
                "--log-opt", "max-size=1m",
                "--log-opt", "max-file=1",
                "--log-opt", "compress=false",
                self.IMAGE,
                "python", "-I", "-B", "-u", "-c", code
            )

            if exit_code != 0:

                raise RuntimeError(
                    f"Container creation failed: {stderr}"
                )

            # 2. Start execution and capture output

            try:

                start_code, stdout, stderr = (
                    await self._docker(
                        "start", "--attach", name,
                        timeout=timeout
                    )
                )

            except OutputLimitExceeded as error:

                return ExecutionResult(
                    status="output_limit",
                    stdout=error.stdout,
                    stderr=error.stderr,
                    exit_code=None,
                    container_name=name
                )

            except TimeoutError:

                return ExecutionResult(
                    status="timeout",
                    stdout="",
                    stderr="Execution deadline exceeded",
                    exit_code=None,
                    container_name=name
                )


            # 3. Inspect actual container exit status

            result_code, state, error = await self._docker(
                "inspect",
                "--format",
                "{{.State.Status}} {{.State.ExitCode}}",
                name
            )

            if result_code != 0:

                raise RuntimeError(
                    f"Container inspection failed: {error}"
                )

            status, exit_code = state.strip().split()

            if status != "exited":
            
                _, state_details, inspect_error = await self._docker(
                    "inspect",
                    "--format",
                    "{{json .State}}",
                    name
                )

                raise RuntimeError(
                    f"Container state: {status}\n"
                    f"Start exit code: {start_code}\n"
                    f"Docker stderr: {stderr}\n"
                    f"State details: {state_details}\n"
                    f"Inspect error: {inspect_error}"
                )

            exit_code = int(exit_code)

            return ExecutionResult(
                status=(
                    "success" if exit_code == 0
                    else "failed"
                ),
                stdout=stdout,
                stderr=stderr,
                exit_code=exit_code,
                container_name=name
            )

        finally:

            # 4. Remove container even after failure

            cleanup_code, _, cleanup_error = (
                await self._docker(
                    "rm", "--force", name
                )
            )

            if (
                cleanup_code != 0
                and "No such container" not in cleanup_error
            ):

                raise RuntimeError(
                    f"Container cleanup failed: {cleanup_error}"
                )
