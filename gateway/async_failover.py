
from gateway.base import AsyncBaseProvider
from gateway.errors import ProviderError


class AsyncSessionFailoverProvider(AsyncBaseProvider):

    def __init__(self, providers):

        if not providers:
            raise ValueError(
                "At least one provider is required"
            )

        self.providers = dict(providers)

        self.active_provider = None

        self.fallback_count = 0

        self.selection_errors = []

    async def complete(self, messages, tools):

        # 1. Continue with the pinned provider

        if self.active_provider is not None:

            provider = self.providers[
                self.active_provider
            ]

            return await provider.complete(
                messages=messages,
                tools=tools
            )

        # 2. Prevent unsafe provider selection
        #    with existing conversation history

        if any(
            message.get("role") in ("assistant", "tool")
            for message in messages
        ):

            raise ProviderError(
                code="unsafe_provider_selection",
                retryable=False
            )

        # 3. Select a provider

        providers = list(self.providers.items())

        for index, (name, provider) in enumerate(
            providers
        ):

            try:

                response = await provider.complete(
                    messages=messages,
                    tools=tools
                )

            except ProviderError as error:

                self.selection_errors.append({
                    "provider": name,
                    "error": error.code
                })

                can_fallback = (
                    error.retryable
                    or error.code == "token_budget_exceeded"
                )

                last_provider = (
                    index == len(providers) - 1
                )

                if not can_fallback or last_provider:
                    raise

                self.fallback_count += 1

                print(
                    f"[ASYNC FAILOVER] {name} failed: "
                    f"{error.code}"
                )

                continue

            # 4. Pin provider after first success

            self.active_provider = name

            print(
                f"[ASYNC FAILOVER] Session pinned to {name}"
            )

            return response

    def get_metrics(self):

        return {
            "active_provider": self.active_provider,
            "fallback_count": self.fallback_count,
            "selection_errors": [
                dict(error)
                for error in self.selection_errors
            ]
        }
