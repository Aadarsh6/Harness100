
from gateway.base import BaseProvider
from gateway.errors import ProviderError



class SessionFailoverProvider(BaseProvider):

    def __init__(self, providers):

        if not providers:
            raise ValueError(
                "At least one provider is required"
            )

        self.providers = dict(providers)

        self.active_provider = None

        self.fallback_count = 0

        self.selection_errors = []

    def _can_fallback(self, error):

        return (
            error.retryable
            or error.code == "token_budget_exceeded"
        )

    def complete(self, messages, tools):

        # 1. Continue using the pinned provider

        if self.active_provider is not None:

            provider = self.providers[
                self.active_provider
            ]

            return provider.complete(
                messages=messages,
                tools=tools
            )

        # 2. Only select providers for fresh sessions

        if any(
            message.get("role") in ("assistant", "tool")
            for message in messages
        ):
            raise ValueError(
                "Provider selection requires a fresh session"
            )

        # 3. Try providers in configured order

        candidates = list(self.providers.items())

        for index, (name, provider) in enumerate(
            candidates
        ):

            print(
                f"[FAILOVER] Trying provider: {name}"
            )

            try:

                response = provider.complete(
                    messages=messages,
                    tools=tools
                )

            except ProviderError as error:

                self.selection_errors.append({
                    "provider": name,
                    "code": error.code
                })

                last_provider = (
                    index == len(candidates) - 1
                )

                if (
                    not self._can_fallback(error)
                    or last_provider
                ):
                    raise

                self.fallback_count += 1

                print(
                    f"[FAILOVER] {name} failed: "
                    f"{error.code}"
                )

                continue

            # 4. Pin successful provider to session

            self.active_provider = name

            print(
                f"[FAILOVER] Session pinned to: {name}"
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
