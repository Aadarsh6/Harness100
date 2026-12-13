
from contextlib import asynccontextmanager
from uuid import UUID
from fastapi import FastAPI, Request
from fastapi import HTTPException, status
from persistence.database import database_pool
from persistence.session_repository import SessionRepository
from api.schemas import SessionCreate, SessionCreated
from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue
from coordination.lease import RedisLeaseManager

from gateway.async_gateway import AsyncLLMGateway
from sandbox.pool import AsyncSandboxPool

from runtime.service import HarnessRuntime

from example.sandbox_harness_demo import (
    SimulatedProvider,
    create_registry,
    verify
)


@asynccontextmanager
async def lifespan(app: FastAPI):

    async with (
        database_pool() as db_pool,
        redis_client() as redis
    ):

        repository = SessionRepository(db_pool)

        queue = RedisJobQueue(redis)
        leases = RedisLeaseManager(redis)

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        gateway = AsyncLLMGateway(
            provider=SimulatedProvider(),
            max_concurrency=2
        )

        runtime = HarnessRuntime(
            repository=repository,
            queue=queue,
            lease_manager=leases,
            gateways={"simulated": gateway},
            sandbox_pool=sandbox_pool,
            registry_factory=lambda: create_registry(
                sandbox_pool
            ),
            verifier=verify,
            worker_count=2
        )

        app.state.runtime = runtime

        try:

            await runtime.start()

            yield

        finally:

            await runtime.close()


app = FastAPI(
    title="Harness100",
    description="Fault-tolerant AI Agent Runtime",
    version="0.1.0",
    lifespan=lifespan
)

@app.post(
    "/sessions",
    response_model=SessionCreated,
    status_code=status.HTTP_202_ACCEPTED
)
async def create_session(
    body: SessionCreate,
    request: Request
):

    runtime = request.app.state.runtime

    if (
        runtime.state != "running"
        or any(task.done() for task in runtime.tasks)
    ):
        raise HTTPException(
            status_code=503,
            detail="Runtime unavailable"
        )

    return await runtime.submit(
        task=body.task,
        instructions=body.instructions,
        max_steps=body.max_steps
    )


@app.get("/sessions/{session_id}")
async def get_session(
    session_id: UUID,
    request: Request
):

    runtime = request.app.state.runtime

    session = await runtime.get_session(
        session_id
    )

    if session is None:

        raise HTTPException(
            status_code=404,
            detail="Session not found"
        )

    return session

@app.get("/health")
async def health():

    return {
        "status": "alive",
        "service": "Harness100"
    }


@app.get("/metrics")
async def metrics(request: Request):

    runtime = request.app.state.runtime

    return await runtime.snapshot()
