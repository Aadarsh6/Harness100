from unittest.mock import Mock, AsyncMock

import pytest

from jsonschema import ValidationError

from agents.research import (
    create_research_profile,
    create_research_registry
)


def test_research_profile():

    search = Mock()

    profile = create_research_profile(search)

    assert profile.name == "research"
    assert profile.version == 1
    assert callable(profile.registry_factory)


def test_research_registry_schema():

    registry = create_research_registry(Mock())

    schemas = registry.get_schemas()

    assert len(schemas) == 1

    assert (
        schemas[0]["function"]["name"]
        == "search_papers"
    )


@pytest.mark.asyncio
async def test_research_tool_execution():

    search = Mock()

    search.search_papers = AsyncMock(
        return_value={
            "success": True,
            "papers": []
        }
    )

    registry = create_research_registry(search)

    result = await registry.execute_async(
        "search_papers",
        {
            "query": "Distributed systems",
            "limit": 3
        }
    )

    assert result["success"] is True

    search.search_papers.assert_awaited_once_with(
        query="Distributed systems",
        limit=3
    )


@pytest.mark.asyncio
async def test_research_tool_validation():

    search = Mock()
    search.search_papers = AsyncMock()

    registry = create_research_registry(search)

    with pytest.raises(ValidationError):

        await registry.execute_async(
            "search_papers",
            {
                "query": "Distributed systems",
                "limit": 100
            }
        )

    search.search_papers.assert_not_awaited()


def test_research_registry_isolation():

    profile = create_research_profile(Mock())

    registry_a = profile.registry_factory()
    registry_b = profile.registry_factory()

    assert registry_a is not registry_b