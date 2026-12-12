
from gateway.base import AsyncBaseProvider


class PinnedSessionProvider(AsyncBaseProvider):

    def __init__(self, provider_name, gateway):

        if not provider_name:
            raise ValueError("Provider name required")

        self.active_provider = provider_name

        self.gateway = gateway

    async def complete(self, messages, tools):

        return await self.gateway.complete(
            messages=messages,
            tools=tools
        )
