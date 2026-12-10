
import time

from gateway.base import BaseProvider
from gateway.errors import ProviderError
from gateway.metrics import GatewayMetrics


class LLMGateway(BaseProvider):

    def __init__(
        self,
        provider,
        max_attempts=3,
        rate_limiter=None,
        token_estimator=None
    ):

        if max_attempts < 1:
            raise ValueError(
                "max_attempts must be at least 1"
            )

        self.provider = provider
        self.max_attempts = max_attempts

        self.rate_limiter = rate_limiter
        self.token_estimator = token_estimator

        self.metrics = GatewayMetrics()

    def complete(self, messages, tools):

        for attempt in range(self.max_attempts):

            # 1. Acquire request and token quota

            if self.rate_limiter is not None:

                wait_start = time.perf_counter()

                try:

                    if self.token_estimator is None:

                        self.rate_limiter.acquire()

                    else:

                        estimated_tokens = (
                            self.token_estimator(
                                messages,
                                tools
                            )
                        )

                        self.rate_limiter.acquire(
                            estimated_tokens=estimated_tokens
                        )

                finally:

                    self.metrics.rate_limit_wait_ms += (
                        time.perf_counter() - wait_start
                    ) * 1000

            # 2. Record the provider attempt

            self.metrics.total_attempts += 1

            if attempt > 0:
                self.metrics.retries += 1

            start = time.perf_counter()

            # 3. Execute the provider request

            try:

                response = self.provider.complete(
                    messages=messages,
                    tools=tools
                )

            # 4. Handle classified provider errors

            except ProviderError as error:

                self.metrics.failed_attempts += 1

                print("[GATEWAY] Error:", error.code)

                last_attempt = (
                    attempt == self.max_attempts - 1
                )

                if not error.retryable or last_attempt:
                    raise

                delay = 2 ** attempt

                if error.retry_after is not None:

                    delay = max(
                        delay,
                        error.retry_after
                    )

                if delay > 30:
                    raise

            # 5. Handle unexpected errors

            except Exception:

                self.metrics.failed_attempts += 1

                raise

            # 6. Record successful responses

            else:

                self.metrics.successful_attempts += 1

                if response.usage is not None:

                    self.metrics.responses_with_usage += 1

                    self.metrics.prompt_tokens += (
                        response.usage.prompt_tokens
                    )

                    self.metrics.completion_tokens += (
                        response.usage.completion_tokens
                    )

                    self.metrics.total_tokens += (
                        response.usage.total_tokens
                    )

                return response

            # 7. Measure provider latency

            finally:

                elapsed_ms = (
                    time.perf_counter() - start
                ) * 1000

                self.metrics.total_latency_ms += (
                    elapsed_ms
                )

            # 8. Wait before the next retry

            print(
                f"[GATEWAY] Retrying in {delay}s "
                f"(attempt {attempt + 2}/{self.max_attempts})"
            )

            time.sleep(delay)

    def get_metrics(self):

        return self.metrics.snapshot()
