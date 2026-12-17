from unittest.mock import Mock, AsyncMock

import pytest

from agents.registry import create_agent_profiles


@pytest.fixture
def services():

    sandbox = Mock()

    academic = Mock()
    academic.search_papers = AsyncMock(
        return_value={"success": True}
    )

    web = Mock()
    web.search_web = AsyncMock(
        return_value={"success": True}
    )

    return sandbox, academic, web


def tool_names(profile):

    registry = profile.create_registry()

    return {
        schema["function"]["name"]
        for schema in registry.get_schemas()
    }


def test_research_v1_unchanged(services):

    sandbox, academic, web = services

    profiles = create_agent_profiles(
        sandbox,
        academic,
        web
    )

    profile = profiles.get("research", 1)

    assert tool_names(profile) == {
        "search_papers"
    }


def test_research_v2_tools(services):

    sandbox, academic, web = services

    profiles = create_agent_profiles(
        sandbox,
        academic,
        web
    )

    profile = profiles.get("research", 2)

    assert tool_names(profile) == {
        "search_papers",
        "search_web"
    }


def test_v2_requires_web_service(services):

    sandbox, academic, _ = services

    profiles = create_agent_profiles(
        sandbox,
        academic
    )

    assert profiles.get("research", 1)

    with pytest.raises(KeyError):

        profiles.get("research", 2)


@pytest.mark.asyncio
async def test_v2_web_search(services):

    sandbox, academic, web = services

    profiles = create_agent_profiles(
        sandbox,
        academic,
        web
    )

    registry = profiles.get(
        "research", 2
    ).create_registry()

    result = await registry.execute_async(
        "search_web",
        {
            "query": "Redis Streams",
            "limit": 2
        }
    )

    assert result["success"] is True

    web.search_web.assert_awaited_once_with(
        query="Redis Streams",
        limit=2
    )


@pytest.mark.asyncio
async def test_v2_academic_search(services):

    sandbox, academic, web = services

    profiles = create_agent_profiles(
        sandbox,
        academic,
        web
    )

    registry = profiles.get(
        "research", 2
    ).create_registry()

    result = await registry.execute_async(
        "search_papers",
        {
            "query": "LLM reliability",
            "limit": 3
        }
    )

    assert result["success"] is True

    academic.search_papers.assert_awaited_once_with(
        query="LLM reliability",
        limit=3
    )