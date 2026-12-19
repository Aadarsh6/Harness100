
import os

import httpx2

from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from dotenv import load_dotenv

from fastapi import (
    APIRouter,
    FastAPI,
    HTTPException,
    Query,
    Request,
    status
)

from openai import (
    AsyncOpenAI,
    DefaultAsyncHttpx2Client
)

from groq import AsyncGroq

from agents.registry import create_agent_profiles

from api.schemas import (
    AgentProfileInfo,
    SessionCreate,
    SessionCreated,
    SessionStatus,
    SessionPage
)

from coordination.redis_client import redis_client
from coordination.job_queue import RedisJobQueue
from coordination.lease import RedisLeaseManager

from gateway.providers.async_openai_provider import (
    AsyncOpenAICompatibleProvider
)

from gateway.providers.async_groq_provider import (
    AsyncGroqProvider
)

from gateway.async_rate_limiter import (
    AsyncSlidingWindowRateLimiter
)

from gateway.rate_limiter import estimate_request_tokens
from gateway.async_gateway import AsyncLLMGateway

from persistence.database import database_pool

from persistence.session_repository import (
    SessionRepository,
    SessionConflictError
)

from runtime.service import HarnessRuntime
from sandbox.pool import AsyncSandboxPool

from tools.academic_search import AsyncAcademicSearch
from tools.web_search import AsyncWebSearch

from tools.page_fetch import AsyncPageFetch

# --------------------------------------------------
# Application lifecycle
# --------------------------------------------------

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
        ) as groq_client,

        httpx2.AsyncClient(
            timeout=15.0,
            follow_redirects=False,
            headers={
                "User-Agent": "Harness100/0.1"
            }
        ) as research_client

    ):

# Persistence and coordination

        # Persistence and coordination

        repository = SessionRepository(db_pool)

        queue = RedisJobQueue(redis)

        leases = RedisLeaseManager(redis)

        # Sandbox infrastructure

        sandbox_pool = AsyncSandboxPool(
            max_concurrency=2,
            max_queue_size=5
        )

        # Gemini provider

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

        # Groq provider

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

        # Provider selection order

        gateways = {
            "gemini": gateway,
            "groq": groq_gateway
        }

        # Built-in agent profiles

        academic_search = AsyncAcademicSearch(
            client=research_client,
            mailto=os.getenv("CROSSREF_EMAIL")
        )

        web_search = AsyncWebSearch(
            client=research_client,
            api_key=os.getenv("TAVILY_API_KEY")
        )

        page_fetch = AsyncPageFetch(
            client=research_client,
            api_key=os.getenv("TAVILY_API_KEY")
        )

        profiles = create_agent_profiles(
            sandbox_pool=sandbox_pool,
            academic_search=academic_search,
            web_search=web_search,
            page_fetch=page_fetch
        )

        # Persistent runtime

        runtime = HarnessRuntime(
            repository=repository,
            queue=queue,
            lease_manager=leases,
            gateways=gateways,
            registry_factory=None,
            sandbox_pool=sandbox_pool,
            verifier=None,
            worker_count=2,
            profiles=profiles
        )

        app.state.runtime = runtime

        try:

            await runtime.start()

            yield

        finally:

            await runtime.close()


router = APIRouter()


# --------------------------------------------------
# Health and infrastructure metrics
# --------------------------------------------------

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


# --------------------------------------------------
# Agent profile discovery
# --------------------------------------------------

@router.get(
    "/profiles",
    response_model=list[AgentProfileInfo]
)
async def list_profiles(request: Request):

    runtime = request.app.state.runtime

    return runtime.list_profiles()


# --------------------------------------------------
# Session creation
# --------------------------------------------------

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

    try:

        return await runtime.submit(
            task=body.task,
            instructions=body.instructions,
            max_steps=body.max_steps,
            agent_type=body.agent_type,
            agent_version=body.agent_version
        )

    except ValueError as error:

        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error


# --------------------------------------------------
# Session listing and pagination
# --------------------------------------------------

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


# --------------------------------------------------
# Session details
# --------------------------------------------------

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


# --------------------------------------------------
# Session cancellation
# --------------------------------------------------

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


# --------------------------------------------------
# Application factory
# --------------------------------------------------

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
