
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from fastapi.testclient import TestClient

from api.main import create_app

from persistence.session_repository import (
    SessionConflictError
)

from unittest.mock import Mock

@pytest.fixture
def api_client():

    session_id = uuid4()

    now = datetime.now(timezone.utc)

    session = {
        "session_id": session_id,
        "task": "Calculate sum",
        "status": "completed",
        "completed_steps": 2,
        "max_steps": 5,
        "provider_name": "simulated",
        "version": 3,
        "fencing_token": 1,
        "created_at": now,
        "updated_at": now,
        "agent_type": "calculator",
        "agent_version": 1,
    }

    runtime = SimpleNamespace(
        state="running",
        tasks=[],

        submit=AsyncMock(
            return_value={
                "session_id": str(session_id),
                "status": "queued",
                "dispatch_status": "published"
            }
        ),

        get_session=AsyncMock(
            return_value=session
        ),

        list_sessions=AsyncMock(
            return_value={
                "items": [session],
                "has_more": False,
                "next_cursor": None
            }
        ),

        snapshot=AsyncMock(
            return_value={
                "state": "running",
                "running_workers": 2
            }
        ),

        cancel_session=AsyncMock(
            return_value={
                "session_id": session_id,
                "status": "cancelled",
                "version": 2
            }
        )
    )

    @asynccontextmanager
    async def test_lifespan(app):

        app.state.runtime = runtime

        yield

    application = create_app(
        lifespan_handler=test_lifespan
    )

    with TestClient(application) as client:

        yield client, runtime, session_id


# 1. Health and metrics

def test_health_and_metrics(api_client):

    client, runtime, session_id = api_client

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "alive"

    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.json()["running_workers"] == 2

    runtime.snapshot.assert_awaited_once()


# 2. Valid session submission

def test_submit_session(api_client):

    client, runtime, session_id = api_client

    response = client.post(
        "/sessions",
        json={
            "task": "Calculate sum",
            "instructions": "Use available tools",
            "max_steps": 5
        }
    )

    assert response.status_code == 202

    assert response.json()["session_id"] == str(
        session_id
    )

    runtime.submit.assert_awaited_once_with(
        task="Calculate sum",
        instructions="Use available tools",
        max_steps=5,
        agent_type="calculator",
        agent_version=1
    )


# 3. Invalid request bodies

def test_invalid_submission(api_client):

    client, runtime, session_id = api_client

    invalid_bodies = [
        {"task": ""},
        {"task": "   "},
        {"task": "Calculate sum", "max_steps": -1},
        {"task": "Calculate sum", "max_steps": "5"},
        {"task": "Calculate sum", "unknown": True}
    ]

    for body in invalid_bodies:

        response = client.post(
            "/sessions",
            json=body
        )

        assert response.status_code == 422

    runtime.submit.assert_not_awaited()


# 4. Runtime unavailable

def test_runtime_unavailable(api_client):

    client, runtime, session_id = api_client

    runtime.state = "stopping"

    response = client.post(
        "/sessions",
        json={"task": "Calculate sum"}
    )

    assert response.status_code == 503

    runtime.submit.assert_not_awaited()


# 5. Retrieve session

def test_get_session(api_client):

    client, runtime, session_id = api_client

    response = client.get(
        f"/sessions/{session_id}"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"

    runtime.get_session.assert_awaited_once_with(
        session_id
    )


# 6. Missing and malformed session IDs

def test_invalid_session_id(api_client):

    client, runtime, session_id = api_client

    runtime.get_session.return_value = None

    response = client.get(
        f"/sessions/{session_id}"
    )

    assert response.status_code == 404

    response = client.get(
        "/sessions/invalid-uuid"
    )

    assert response.status_code == 422

    assert runtime.get_session.await_count == 1


# 7. Session filtering and pagination

def test_list_sessions(api_client):

    client, runtime, session_id = api_client

    timestamp = datetime.now(timezone.utc)

    response = client.get(
        "/sessions",
        params={
            "status": "completed",
            "limit": 5,
            "before_created_at": timestamp.isoformat(),
            "before_session_id": str(session_id)
        }
    )

    assert response.status_code == 200
    assert len(response.json()["items"]) == 1
    assert response.json()["has_more"] is False

    runtime.list_sessions.assert_awaited_once_with(
        session_status="completed",
        limit=5,
        before_created_at=timestamp,
        before_session_id=session_id
    )


# 8. Invalid pagination and filters

def test_invalid_list_parameters(api_client):

    client, runtime, session_id = api_client

    invalid_queries = [
        {"status": "unknown"},
        {"limit": 0},
        {"limit": 10000},
        {"before_session_id": str(session_id)},
        {
            "before_created_at": "2026-12-13T10:00:00",
            "before_session_id": str(session_id)
        }
    ]

    for params in invalid_queries:

        response = client.get(
            "/sessions",
            params=params
        )

        assert response.status_code == 422

    runtime.list_sessions.assert_not_awaited()


# 9. Successful cancellation

def test_cancel_session(api_client):

    client, runtime, session_id = api_client

    response = client.post(
        f"/sessions/{session_id}/cancel"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

    runtime.cancel_session.assert_awaited_once_with(
        session_id
    )


# 10. Cancellation error handling

def test_cancel_errors(api_client):

    client, runtime, session_id = api_client

    runtime.cancel_session.side_effect = (
        SessionConflictError(
            "Session is already terminal"
        )
    )

    response = client.post(
        f"/sessions/{session_id}/cancel"
    )

    assert response.status_code == 409

    runtime.cancel_session.side_effect = None

    runtime.cancel_session.return_value = None

    response = client.post(
        f"/sessions/{session_id}/cancel"
    )

    assert response.status_code == 404



def test_list_profiles(api_client):

    client, runtime, _ = api_client

    runtime.list_profiles = Mock(
        return_value=[
            {
                "name": "calculator",
                "version": 1,
                "description": "Calculator agent",
                "default_instructions": "Use calculation tools."
            }
        ]
    )

    response = client.get("/profiles")

    assert response.status_code == 200

    profiles = response.json()

    assert len(profiles) == 1
    assert profiles[0]["name"] == "calculator"
    assert profiles[0]["version"] == 1

    runtime.list_profiles.assert_called_once()


def test_submit_explicit_profile(api_client):

    client, runtime, _ = api_client

    response = client.post(
        "/sessions",
        json={
            "task": "Find research papers",
            "instructions": "Search academic sources",
            "agent_type": "research",
            "agent_version": 2,
            "max_steps": 5
        }
    )

    assert response.status_code == 202

    runtime.submit.assert_awaited_once_with(
        task="Find research papers",
        instructions="Search academic sources",
        agent_type="research",
        agent_version=2,
        max_steps=5
    )


def test_submit_without_instructions(api_client):

    client, runtime, _ = api_client

    response = client.post(
        "/sessions",
        json={
            "task": "Calculate sum"
        }
    )

    assert response.status_code == 202

    runtime.submit.assert_awaited_once_with(
        task="Calculate sum",
        instructions=None,
        agent_type="calculator",
        agent_version=1,
        max_steps=10
    )


def test_unknown_profile_returns_422(api_client):

    client, runtime, _ = api_client

    runtime.submit.side_effect = ValueError(
        "Unknown agent profile: research v99"
    )

    response = client.post(
        "/sessions",
        json={
            "task": "Research task",
            "agent_type": "research",
            "agent_version": 99
        }
    )

    assert response.status_code == 422

    assert response.json()["detail"] == (
        "Unknown agent profile: research v99"
    )


def test_invalid_profile_version(api_client):

    client, runtime, _ = api_client

    response = client.post(
        "/sessions",
        json={
            "task": "Calculate sum",
            "agent_type": "calculator",
            "agent_version": 0
        }
    )

    assert response.status_code == 422

    runtime.submit.assert_not_awaited()
