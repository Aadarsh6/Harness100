
import os

from contextlib import asynccontextmanager

from dotenv import load_dotenv

from redis.asyncio import Redis


@asynccontextmanager
async def redis_client(max_connections=10):

    load_dotenv()

    client = Redis(
        host=os.getenv(
            "HARNESS_REDIS_HOST",
            "127.0.0.1"
        ),

        port=int(os.getenv(
            "HARNESS_REDIS_PORT",
            "6380"
        )),

        decode_responses=True,

        max_connections=max_connections,

        socket_connect_timeout=5,

        socket_timeout=5
    )

    try:

        await client.ping()

        yield client

    finally:

        await client.aclose()
