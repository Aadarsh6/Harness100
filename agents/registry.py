from agents.calculator import create_calculator_profile

from agents.research import (
    create_research_profile,
    create_web_research_profile,
    create_document_research_profile
)

from runtime.agent_profiles import AgentProfileRegistry
from sandbox.pool import AsyncSandboxPool

from tools.academic_search import AsyncAcademicSearch
from tools.web_search import AsyncWebSearch
from tools.page_fetch import AsyncPageFetch


def create_agent_profiles(
    sandbox_pool: AsyncSandboxPool,
    academic_search: AsyncAcademicSearch | None = None,
    web_search: AsyncWebSearch | None = None,
    page_fetch: AsyncPageFetch | None = None
) -> AgentProfileRegistry:

    profiles = AgentProfileRegistry()

    profiles.register(
        create_calculator_profile(sandbox_pool)
    )

    if academic_search is not None:

        profiles.register(
            create_research_profile(academic_search)
        )

        if web_search is not None:

            profiles.register(
                create_web_research_profile(
                    academic_search,
                    web_search
                )
            )

            if page_fetch is not None:

                profiles.register(
                    create_document_research_profile(
                        academic_search,
                        web_search,
                        page_fetch
                    )
                )

    return profiles