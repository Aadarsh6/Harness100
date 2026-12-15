import os
import httpx2

from dotenv import load_dotenv

from openai import (
    AsyncOpenAI,
    DefaultAsyncHttpx2Client
)

from gateway.providers.async_openai_provider import (
    AsyncOpenAICompatibleProvider
)

from gateway.async_rate_limiter import (
    AsyncSlidingWindowRateLimiter
)

from gateway.rate_limiter import (
    estimate_request_tokens
)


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

from example.sandbox_harness_demo import create_registry

from groq import AsyncGroq

from gateway.providers.async_groq_provider import (
    AsyncGroqProvider
)

from datetime import datetime
from fastapi import Query

from api.schemas import (
    SessionStatus,
    SessionPage
)
from persistence.session_repository import SessionConflictError
from fastapi import APIRouter

from gateway.base import AsyncBaseProvider
from gateway.errors import ProviderError



class FaultInjectedProvider(AsyncBaseProvider):

    async def complete(self, messages, tools):

        print("[FAULT INJECTION] Simulated HTTP 503")

        raise ProviderError(
            code="http_503",
            retryable=True
        )
    
@asynccontextmanager
async def lifespan(app: FastAPI):

    load_dotenv()

    async with (
        database_pool() as db_pool,
        redis_client() as redis,

        AsyncOpenAI(
            api_key=os.environ["GEMINI_API_KEY"],
            base_url=(
                "https://generativelanguage.googleapis.com/"
                "v1beta/openai/"
            ),
            max_retries=0,
            timeout=30.0,

            http_client=DefaultAsyncHttpx2Client(
                transport=httpx2.AsyncHTTPTransport(
                    local_address="0.0.0.0"
                ),
                timeout=httpx2.Timeout(
                    30.0,
                    connect=5.0
                )
            )
                ) as gemini_client,

        AsyncGroq(
            api_key=os.environ["GROQ_API_KEY"],
            max_retries=0,
            timeout=30.0
        ) as groq_client
    ):

        repository = SessionRepository(db_pool)

        queue = RedisJobQueue(redis)

        leases = RedisLeaseManager(redis)

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        provider = AsyncOpenAICompatibleProvider(
            client=gemini_client,
            model=os.environ["GEMINI_MODEL"]
        )

        limiter = AsyncSlidingWindowRateLimiter(
            max_requests=2,
            window_seconds=5,
            max_tokens=6000
        )

        gateway = AsyncLLMGateway(
            provider=provider,
            rate_limiter=limiter,
            token_estimator=estimate_request_tokens,
            reconcile_usage=True,
            max_concurrency=2
        )

        groq_provider = AsyncGroqProvider(
            client=groq_client,
            model=os.environ["GROQ_MODEL"]
        )

        groq_limiter = AsyncSlidingWindowRateLimiter(
            max_requests=2,
            window_seconds=5,
            max_tokens=6000
        )

        groq_gateway = AsyncLLMGateway(
            provider=groq_provider,
            rate_limiter=groq_limiter,
            token_estimator=estimate_request_tokens,
            reconcile_usage=True,
            max_concurrency=2
        )

        fault_gateway = AsyncLLMGateway(
            provider=FaultInjectedProvider(),
            max_attempts=3,
            max_concurrency=2
        )
        
        gateways = {
            "fault_injected_primary": fault_gateway,
            "gemini": gateway,
            "groq": groq_gateway
        }
        
        runtime = HarnessRuntime(
            repository=repository,
            queue=queue,
            lease_manager=leases,
            gateways=gateways,
            sandbox_pool=sandbox_pool,
            registry_factory=lambda: create_registry(
                sandbox_pool
            ),
            verifier=None,
            worker_count=2
        )

        app.state.runtime = runtime

        try:

            await runtime.start()

            yield

        finally:

            await runtime.close()



router = APIRouter()


@router.get(
    "/sessions",
    response_model=SessionPage
)
async def list_sessions(
    request: Request,

    session_status: SessionStatus | None = Query(
        default=None,
        alias="status"
    ),

    limit: int = Query(
        default=20,
        ge=1,
        le=100
    ),

    before_created_at: datetime | None = None,

    before_session_id: UUID | None = None
):

    if (
        (before_created_at is None)
        != (before_session_id is None)
    ):

        raise HTTPException(
            status_code=422,
            detail="Both cursor fields are required"
        )

    if (
        before_created_at is not None
        and before_created_at.utcoffset() is None
    ):

        raise HTTPException(
            status_code=422,
            detail="Cursor timestamp requires a timezone"
        )

    runtime = request.app.state.runtime

    return await runtime.list_sessions(
        session_status=session_status,
        limit=limit,
        before_created_at=before_created_at,
        before_session_id=before_session_id
    )


@router.post("/sessions/{session_id}/cancel")
async def cancel_session(
    session_id: UUID,
    request: Request
):

    runtime = request.app.state.runtime

    try:

        session = await runtime.cancel_session(
            session_id
        )

    except SessionConflictError as error:

        raise HTTPException(
            status_code=409,
            detail=str(error)
        ) from error

    if session is None:

        raise HTTPException(
            status_code=404,
            detail="Session not found"
        )

    return {
        "session_id": session["session_id"],
        "status": session["status"],
        "version": session["version"]
    }


@router.post(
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


@router.get("/sessions/{session_id}")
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

@router.get("/health")
async def health():

    return {
        "status": "alive",
        "service": "Harness100"
    }


@router.get("/metrics")
async def metrics(request: Request):

    runtime = request.app.state.runtime

    return await runtime.snapshot()


def create_app(lifespan_handler=lifespan):

    application = FastAPI(
        title="Harness100",
        description="Fault-tolerant AI Agent Runtime",
        version="0.1.0",
        lifespan=lifespan_handler
    )

    application.include_router(router)

    return application


app = create_app()