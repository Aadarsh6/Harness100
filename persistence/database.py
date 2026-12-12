
import asyncio
import os

from contextlib import asynccontextmanager

import asyncpg

from dotenv import load_dotenv


@asynccontextmanager
async def database_pool(min_size=1, max_size=5):

    load_dotenv()

    pool = await asyncpg.create_pool(
        host=os.getenv("HARNESS_DB_HOST", "127.0.0.1"),

        port=int(os.getenv("HARNESS_DB_PORT", "5433")),

        database=os.getenv("HARNESS_DB_NAME", "harness100"),

        user=os.getenv("HARNESS_DB_USER", "harness100"),

        password=os.environ["HARNESS_DB_PASSWORD"],

        min_size=min_size,
        max_size=max_size,

        timeout=5,
        command_timeout=10
    )

    try:

        yield pool

    finally:

        await asyncio.wait_for(
            pool.close(),
            timeout=10
        )
