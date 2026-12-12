
import asyncio
import json

from sandbox.docker_executor import AsyncDockerExecutor


# Trusted diagnostic programs

SECURITY_CHECK = """
import os
import json
import errno
import socket
from pathlib import Path

status = dict(
    line.split(":", 1)
    for line in Path("/proc/self/status").read_text().splitlines()
    if ":" in line
)

try:
    Path("/tmp/harness100-test.txt").write_text("test")
    filesystem_read_only = False
except OSError as error:
    filesystem_read_only = error.errno == errno.EROFS

interfaces = [
    name
    for _, name in socket.if_nameindex()
]

print(json.dumps({
    "uid": os.getuid(),
    "gid": os.getgid(),
    "network_interfaces": interfaces,
    "filesystem_read_only": filesystem_read_only,
    "effective_capabilities": int(status["CapEff"].strip(), 16),
    "bounding_capabilities": int(status["CapBnd"].strip(), 16),
    "no_new_privileges": int(status["NoNewPrivs"].strip())
}))
"""


RESOURCE_CHECK = """
import json
from pathlib import Path

root = Path("/sys/fs/cgroup")

if not (root / "cgroup.controllers").exists():
    raise RuntimeError("This diagnostic requires cgroup v2")

quota, period = (root / "cpu.max").read_text().split()

print(json.dumps({
    "memory_limit_bytes": int(
        (root / "memory.max").read_text().strip()
    ),
    "swap_limit_bytes": int(
        (root / "memory.swap.max").read_text().strip()
    ),
    "cpu_limit": int(quota) / int(period),
    "process_limit": int(
        (root / "pids.max").read_text().strip()
    )
}))
"""


WRITE_MARKER = """
from pathlib import Path

marker = Path("/dev/shm/harness100-marker")

marker.write_text("session-specific-data")

assert marker.read_text() == "session-specific-data"

print("marker_created")
"""


CHECK_MARKER = """
from pathlib import Path

marker = Path("/dev/shm/harness100-marker")

assert not marker.exists()

print("marker_absent")
"""


async def main():

    executor = AsyncDockerExecutor()

    # 1. Security restrictions

    print("\n--- Security Restrictions ---")

    result = await executor.execute(
        SECURITY_CHECK,
        timeout=10
    )

    assert result.status == "success", result.stderr

    security = json.loads(result.stdout)

    print(json.dumps(security, indent=4))

    assert security["uid"] == 1000
    assert security["gid"] == 1000
    assert security["network_interfaces"] == ["lo"]
    assert security["filesystem_read_only"] is True
    assert security["effective_capabilities"] == 0
    assert security["bounding_capabilities"] == 0
    assert security["no_new_privileges"] == 1

    print("[PASS] Security restrictions")

    # 2. Resource limits

    print("\n--- Resource Limits ---")

    result = await executor.execute(
        RESOURCE_CHECK,
        timeout=10
    )

    assert result.status == "success", result.stderr

    resources = json.loads(result.stdout)

    print(json.dumps(resources, indent=4))

    assert resources["memory_limit_bytes"] == 128 * 1024 ** 2
    assert resources["swap_limit_bytes"] == 0
    assert resources["cpu_limit"] == 0.5
    assert resources["process_limit"] == 64

    print("[PASS] Resource limit configuration")

    # 3. Ephemeral container state

    print("\n--- Container State Isolation ---")

    first = await executor.execute(
        WRITE_MARKER,
        timeout=10
    )

    assert first.status == "success", first.stderr
    assert first.stdout.strip() == "marker_created"

    second = await executor.execute(
        CHECK_MARKER,
        timeout=10
    )

    assert second.status == "success", second.stderr
    assert second.stdout.strip() == "marker_absent"

    assert first.container_name != second.container_name

    print("First container:", first.container_name)
    print("Second container:", second.container_name)

    print("[PASS] Container state isolation")

    print("\n[TEST] Sandbox isolation checks passed")


if __name__ == "__main__":

    asyncio.run(main())
