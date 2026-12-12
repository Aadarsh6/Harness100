
from dataclasses import asdict

from sandbox.pool import AsyncSandboxPool


def create_computation_tool(pool: AsyncSandboxPool):

    async def calculate_sum(number: int):

        if type(number) is not int:
            raise ValueError("Integer required")

        if not 0 <= number <= 1_000_000:
            raise ValueError("Number outside allowed range")

        code = f"print(sum(range({number + 1})))"

        result = await pool.execute(
            code,
            timeout=5
        )

        return asdict(result)

    return calculate_sum
