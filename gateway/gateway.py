
import time

from gateway.base import BaseProvider
from gateway.errors import ProviderError


class LLMGateway(BaseProvider):

    def __init__(self, provider, max_attempts=3):

        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")

        self.provider = provider
        self.max_attempts = max_attempts

    def complete(self, messages, tools):

        for attempt in range(self.max_attempts):

            try:
                return self.provider.complete(
                    messages=messages,
                    tools=tools
                )

            except ProviderError as error:

                print("[GATEWAY] Error:", error.code)

                last_attempt = (
                    attempt == self.max_attempts - 1
                )

                if not error.retryable or last_attempt:
                    raise

                delay = 2 ** attempt #? Instead of immediately sending another request after a failure, we progressively increase the waiting time.

                if error.retry_after is not None:
                    delay = max(delay, error.retry_after)

                if delay > 30:
                    raise

                print(
                    f"[GATEWAY] Retrying in {delay}s "
                    f"(attempt {attempt + 2}/{self.max_attempts})"
                )

                time.sleep(delay)
